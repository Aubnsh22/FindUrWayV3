import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.models.db_models import JobListing, SearchConversation
from app.services.assistant_intent import SearchFilters, merge_turn
from app.services.assistant_intent import LLMRole
from app.services.assistant_graph import run_search_graph


def test_refinement_preserves_and_overrides_hard_constraints():
    first = merge_turn("Find AI internships in Morocco")
    second = merge_turn("Only Casablanca and Rabat", first)
    assert second.query == first.query
    assert second.opportunity_type == "internship"
    assert second.cities == ["casablanca", "rabat"]
    third = merge_turn("Exclude unpaid internships", second)
    assert third.exclude_unpaid and third.cities == second.cities
    assert merge_turn("Any city, on-site is fine", third).cities == []
    assert SearchFilters.model_validate(third.model_dump()).as_intent().opportunity_type == "internship"
    switched = merge_turn("Find actuarial internships in Rabat", second)
    assert switched.query == "actuarial" and switched.cities == ["rabat"]
    assert merge_turn("Find only Casablanca", switched).query == "actuarial"


def test_optional_model_cannot_replace_explicit_constraints():
    inferred = LLMRole(profession="senior software engineer", language="en")
    filters = merge_turn("Find paid PFE internships in Casablanca", llm_role=inferred)
    assert filters.opportunity_type == "internship"
    assert filters.pfe_only and filters.paid_only
    assert filters.cities == ["casablanca"]
    assert filters.query != inferred.profession


@pytest.mark.asyncio
async def test_authenticated_graph_search_memory_and_isolation(setup_db):
    for i, (title, location) in enumerate([
        ("AI Engineering Internship", "Casablanca, Morocco"),
        ("Unpaid AI Engineering Internship", "Rabat, Morocco"),
        ("Senior AI Engineer", "Casablanca, Morocco"),
    ]):
        setup_db.add(JobListing(
            job_id=f"fixture:assistant-{i}", title=title, company="Example",
            location=location, description="Machine learning engineer Python internship",
            source="fixture", url=f"https://example.org/jobs/{i}",
            opportunity_type="internship" if i < 2 else "job",
            listing_status="active", is_demo=False,
        ))
    setup_db.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        signup = await client.post("/api/auth/signup", json={
            "email": "assistant@example.com", "username": "assistant_user", "password": "strong-pass-123"
        })
        client.headers["Authorization"] = f"Bearer {signup.json()['access_token']}"
        first = await client.post("/api/assistant/search", json={
            "message": "Find AI internships in Morocco", "allow_external": False
        })
        assert first.status_code == 200, first.text
        data = first.json()
        conversation_id = data["conversation_id"]
        assert data["model_used"] is False and data["external_searched"] is False
        assert [step["node"] for step in data["trace"]] == ["understand", "local_retrieve", "rank"]
        assert len(data["jobs"]) == 2
        second = await client.post("/api/assistant/search", json={
            "message": "Only Casablanca and Rabat", "conversation_id": conversation_id,
            "allow_external": False,
        })
        assert second.status_code == 200
        assert second.json()["filters"]["opportunity_type"] == "internship"
        assert second.json()["filters"]["cities"] == ["casablanca", "rabat"]
        third = await client.post("/api/assistant/search", json={
            "message": "Exclude unpaid internships", "conversation_id": conversation_id,
            "allow_external": False,
        })
        assert third.status_code == 200
        assert third.json()["filters"]["exclude_unpaid"]
        assert len(third.json()["jobs"]) == 1
        stored = setup_db.query(SearchConversation).filter_by(id=conversation_id).one()
        assert "message" not in stored.intent_state
        assert "profile" not in stored.intent_state
        other = await client.post("/api/auth/signup", json={
            "email": "other@example.com", "username": "other_user", "password": "strong-pass-123"
        })
        client.headers["Authorization"] = f"Bearer {other.json()['access_token']}"
        forbidden = await client.post("/api/assistant/search", json={
            "message": "Only Rabat", "conversation_id": conversation_id, "allow_external": False
        })
        assert forbidden.status_code == 404
        client.headers["Authorization"] = f"Bearer {signup.json()['access_token']}"
        reset = await client.delete(f"/api/assistant/conversations/{conversation_id}")
        assert reset.status_code == 204
        assert setup_db.query(SearchConversation).filter_by(id=conversation_id).first() is None


@pytest.mark.asyncio
async def test_assistant_requires_authentication():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/assistant/search", json={"message": "Find internships", "allow_external": False})
        assert response.status_code == 401


@pytest.mark.asyncio
async def test_provider_failure_keeps_local_results_and_terminates(setup_db, monkeypatch):
    setup_db.add(JobListing(
        job_id="fixture:failure", title="Data Engineer Internship", company="Example",
        location="Casablanca, Morocco", description="Python data engineering internship",
        source="fixture", url="https://example.org/failure", opportunity_type="internship",
        listing_status="active", is_demo=False,
    ))
    setup_db.commit()

    async def broken_feed(*args, **kwargs):
        raise ConnectionError("simulated provider outage")

    monkeypatch.setattr("app.services.assistant_graph.JobSourceManager.fetch_all", broken_feed)
    result = await run_search_graph(
        setup_db, message="Find data engineering internships in Casablanca",
        allow_external=True,
    )
    assert result["external_error"] is True
    assert [step["node"] for step in result["trace"]] == [
        "understand", "local_retrieve", "external_retrieve", "rank",
    ]
    assert [job["job_id"] for job in result["jobs"]] == ["fixture:failure"]


@pytest.mark.asyncio
async def test_ai_title_alias_retrieves_role_without_broadening_to_frontend(setup_db):
    for suffix, title in [("ai", "AI Research Internship"), ("front", "Frontend Internship")]:
        setup_db.add(JobListing(
            job_id=f"fixture:{suffix}", title=title, company="Example",
            location="Casablanca, Morocco", description="Student placement",
            source="fixture", url=f"https://example.org/{suffix}",
            opportunity_type="internship", listing_status="active", is_demo=False,
        ))
    setup_db.commit()
    result = await run_search_graph(
        setup_db, message="Find AI internships in Casablanca", allow_external=False,
    )
    assert [job["job_id"] for job in result["jobs"]] == ["fixture:ai"]


@pytest.mark.asyncio
async def test_generic_internship_search_keeps_professions_diverse(setup_db):
    for suffix, title in [("design", "Design Internship"), ("data", "Data Engineering Internship")]:
        setup_db.add(JobListing(
            job_id=f"fixture:{suffix}", title=title, company="Example",
            location="Casablanca, Morocco", description="Student placement",
            source="fixture", url=f"https://example.org/{suffix}",
            opportunity_type="internship", listing_status="active", is_demo=False,
        ))
    setup_db.commit()
    result = await run_search_graph(
        setup_db, message="Find internships in Casablanca", allow_external=False,
    )
    assert result["filters"]["query"] == ""
    assert {job["job_id"] for job in result["jobs"]} == {"fixture:design", "fixture:data"}

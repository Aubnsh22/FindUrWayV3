import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.models.db_models import JobListing
from app.services.assistant_graph import run_search_graph
from app.services.search_quality import broader_suggestions, deduplicate_jobs, role_matches
from app.services.search_intent import parse_search_intent


def _job(identifier, title, description, *, city="Casablanca", country="Morocco", company="Example"):
    return {
        "job_id": identifier, "title": title, "company": company,
        "location": f"{city}, {country}", "description": description,
        "source": "fixture", "url": f"https://example.org/jobs/{identifier}",
        "opportunity_type": "internship", "listing_status": "active", "is_demo": False,
    }


def test_near_identical_postings_collapse_but_distinct_requisitions_remain():
    common = "Build Python data pipelines, validate data, collaborate with engineers and document every transformation. " * 3
    first = _job("one", "Data Engineer PFE", common)
    duplicate = _job("two", "Data Engineer PFE", common.replace("document every", "document each", 1))
    distinct = _job("three", "Data Engineer PFE", "Work on a different cloud migration project. " * 7)
    results = deduplicate_jobs([first, duplicate, distinct])
    assert len(results) == 2
    assert len(results[0]["source_references"]) == 2
    assert results[1]["job_id"] == "fixture:three"


def test_broader_results_identify_relaxed_field_and_keep_city_first():
    intent = parse_search_intent("Find AI PFE internships in Casablanca")
    records = [
        _job("data", "PFE Data Analyst", "Reporting with SQL and dashboards."),
        _job("ai", "PFE AI Engineer", "Build machine learning models.", city="Tangier"),
        _job("unrelated", "Accounting Internship", "General accounting tasks."),
    ]
    suggestions = broader_suggestions(records, intent, set())
    assert [item["job_id"] for item in suggestions] == ["fixture:data", "fixture:ai"]
    assert "profession is not confirmed" in suggestions[0]["reason"]
    assert "outside the requested city" in suggestions[1]["reason"]


def test_broader_internship_search_keeps_contract_and_labels_adjacent_role():
    intent = parse_search_intent("Find AI internships in Casablanca")
    records = [
        _job("data", "Data Analyst Internship", "Reporting with SQL and dashboards."),
        _job("unrelated", "Recruitment Internship", "Screen candidate applications."),
    ]
    suggestions = broader_suggestions(records, intent, set())
    assert [item["job_id"] for item in suggestions] == ["fixture:data"]
    assert "profession is not confirmed" in suggestions[0]["reason"]


def test_ai_word_boundary_does_not_match_stagiaire():
    assert not role_matches(_job("one", "Stagiaire PFE Comptable", "Accounting tasks"), "machine learning engineer")
    assert not role_matches(_job("hr", "Stagiaire Chargée de Recrutement", "Our company develops artificial intelligence solutions."), "machine learning engineer")
    assert role_matches(_job("two", "Stages PFE DataLab", "Projects in intelligence artificielle"), "machine learning engineer")


@pytest.mark.asyncio
async def test_assistant_prioritizes_morocco_for_broad_search(setup_db):
    for identifier, city in [("paris", "Paris"), ("casa", "Casablanca")]:
        setup_db.add(JobListing(**_job(identifier, "Data Engineering Internship", "Python and SQL pipelines",
                                       city=city, country="France" if city == "Paris" else "Morocco")))
    setup_db.commit()
    result = await run_search_graph(setup_db, message="Find data engineering internships", allow_external=False)
    assert [job["job_id"] for job in result["jobs"]] == ["fixture:casa", "fixture:paris"]


@pytest.mark.asyncio
async def test_assistant_shows_labeled_nearby_pfe_when_exact_ai_is_unavailable(setup_db):
    setup_db.add(JobListing(**_job("data", "PFE Data Analyst", "SQL reporting and dashboards.")))
    setup_db.commit()
    result = await run_search_graph(
        setup_db, message="Find AI PFE internships in Casablanca", allow_external=False,
    )
    assert result["jobs"] == []
    assert [job["job_id"] for job in result["suggestions"]] == ["fixture:data"]


@pytest.mark.asyncio
async def test_analysis_finds_real_ai_pfe_and_does_not_repeat_unrelated_work(setup_db, monkeypatch):
    data = _job("data", "Stagiaire PFE Data Analyst", "SQL reporting and dashboards.")
    ai = _job("ai", "Stages PFE DataLab", "Projects in intelligence artificielle and machine learning.", company="Coface")
    for item in (data, ai):
        setup_db.add(JobListing(**item))
    setup_db.commit()

    async def no_external(*args, **kwargs):
        return []

    monkeypatch.setattr("app.services.job_source_manager.JobSourceManager.fetch_all", no_external)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/analyze", json={"text": "Find a PFE internship in Casablanca in AI"})
        short_response = await client.post("/api/analyze", json={"text": "AI PFE Casa"})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert [job["job_id"] for job in payload["jobs"]] == ["fixture:ai"]
    assert payload["jobs"][0]["score_basis"] == "query_relevance"
    assert payload["jobs"][0]["match_percentage"] >= 80
    assert [job["job_id"] for job in payload["broader_suggestions"]] == ["fixture:data"]
    assert short_response.status_code == 200
    assert [job["job_id"] for job in short_response.json()["jobs"]] == ["fixture:ai"]


@pytest.mark.asyncio
async def test_analysis_returns_labeled_nearby_listings_if_exact_feed_is_thin(setup_db, monkeypatch):
    setup_db.add(JobListing(**_job("data", "Stagiaire PFE Data Analyst", "SQL reporting and dashboards.")))
    setup_db.commit()

    async def no_external(*args, **kwargs):
        return []

    monkeypatch.setattr("app.services.job_source_manager.JobSourceManager.fetch_all", no_external)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/analyze", json={"text": "Find a PFE internship in Casablanca in AI"})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["jobs"] == []
    assert [job["job_id"] for job in payload["broader_suggestions"]] == ["fixture:data"]

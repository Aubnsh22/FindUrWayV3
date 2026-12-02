import pytest
import io
from docx import Document
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.models.db_models import JobListing
from app.services.job_source_manager import JobSourceManager


@pytest.fixture
def client():
    transport = ASGITransport(app=app)
    return AsyncClient(transport=transport, base_url="http://test")


@pytest.mark.asyncio
async def test_root_endpoint(client):
    resp = await client.get("/")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "running"


@pytest.mark.asyncio
async def test_health_endpoint(client):
    resp = await client.get("/health")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_analyze_invalid_empty(client):
    resp = await client.post("/api/analyze", json={})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_analyze_invalid_short(client):
    resp = await client.post("/api/analyze", json={"text": "Hi"})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_analyze_valid(client):
    resp = await client.post("/api/analyze", json={
        "text": "I am a data scientist with experience in Python, SQL, and machine learning."
    })
    assert resp.status_code == 200
    data = resp.json()
    assert "jobs" in data
    assert "skills" in data


@pytest.mark.asyncio
async def test_prompt_specific_internship_city(client):
    response = await client.post("/api/analyze", json={"text": "I know Python and SQL. Seeking a data engineering internship in Tangier.", "include_demo": True})
    assert response.status_code == 200
    data = response.json()
    assert data["search_context"]["opportunity_type"] == "internship"
    assert data["search_context"]["cities"] == ["tangier"]
    assert data["jobs"]
    assert all("internship" in job["title"].lower() and "tangier" in job["location"].lower() for job in data["jobs"])
    assert data["search_links"][0]["source"] == "LinkedIn"


@pytest.mark.asyncio
async def test_docx_cv_with_search_preferences(client):
    document = Document()
    document.add_paragraph("I know Python, SQL, Spark and Airflow. I seek a data engineering internship.")
    content = io.BytesIO()
    document.save(content)
    response = await client.post("/api/analyze/cv", files={
        "file": ("profile.docx", content.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    }, data={"preferred_city": "Tangier", "opportunity_type": "internship"})
    assert response.status_code == 200
    result = response.json()
    assert result["search_context"]["cities"] == ["Tangier"]
    assert all("tangier" in job["location"].lower() for job in result["jobs"])


@pytest.mark.asyncio
async def test_jobs_search(client):
    resp = await client.get("/api/jobs/search?query=data+scientist&limit=5")
    assert resp.status_code == 200
    data = resp.json()
    assert "jobs" in data


@pytest.mark.asyncio
async def test_real_local_results_skip_external_fetch(client, setup_db, monkeypatch):
    for i in range(10):
        setup_db.add(JobListing(job_id=f"fixture:real-{i}", title="Data Engineer",
                                company="Example", location="Casablanca", description="Python SQL pipelines",
                                category="Data Engineering", source="fixture", is_demo=False))
    setup_db.add(JobListing(job_id="fixture:demo", title="Data Engineer", company="Demo",
                            location="Casablanca", description="Python", category="Data Engineering",
                            source="fixture", is_demo=True))
    setup_db.add(JobListing(job_id="fixture:expired", title="Data Engineer", company="Expired",
                            location="Casablanca", description="Python", category="Data Engineering",
                            source="fixture", is_demo=False, listing_status="expired"))
    setup_db.commit()

    async def forbidden_fetch(*args, **kwargs):
        raise AssertionError("local sufficiency should skip providers")

    monkeypatch.setattr(JobSourceManager, "fetch_all", forbidden_fetch)
    result = await client.post("/api/analyze", json={"text": "Seeking a data engineer job in Casablanca with Python and SQL"})
    assert result.status_code == 200
    assert result.json()["search_context"]["external_searched"] is False
    assert len(result.json()["jobs"]) == 10  # identical titles can be distinct requisitions
    assert all(not job["is_demo"] for job in result.json()["jobs"])
    browse = await client.get("/api/jobs/search?query=Data+Engineer&location=Casablanca")
    assert browse.json()["total"] == 10
    browse_demo = await client.get("/api/jobs/search?query=Data+Engineer&location=Casablanca&include_demo=true")
    assert browse_demo.json()["total"] == 11


@pytest.mark.asyncio
async def test_jobs_categories(client):
    resp = await client.get("/api/jobs/categories")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list)


@pytest.mark.asyncio
async def test_jobs_trending(client):
    resp = await client.get("/api/jobs/trending")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_saved_jobs_crud(client):
    signup = await client.post("/api/auth/signup", json={"email": "save@example.com", "username": "save_user", "password": "strong-pass-123"})
    assert signup.status_code == 200
    client.headers["Authorization"] = f"Bearer {signup.json()['access_token']}"
    job = {
        "job_id": "test_save_001",
        "title": "Test Job",
        "company": "Test Corp",
        "category": "Data Science",
    }
    resp = await client.post("/api/saved-jobs/", json=job)
    assert resp.status_code == 200

    resp = await client.get("/api/saved-jobs/")
    assert resp.status_code == 200
    jobs = resp.json()
    saved_ids = [j.get("job_id") for j in jobs]
    assert "test_save_001" in saved_ids

    resp = await client.delete("/api/saved-jobs/test_save_001")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_saved_jobs_count(client):
    signup = await client.post("/api/auth/signup", json={"email": "count@example.com", "username": "count_user", "password": "strong-pass-123"})
    client.headers["Authorization"] = f"Bearer {signup.json()['access_token']}"
    resp = await client.get("/api/saved-jobs/count")
    assert resp.status_code == 200
    data = resp.json()
    assert "count" in data


@pytest.mark.asyncio
async def test_anonymous_saved_jobs_are_rejected(client):
    resp = await client.get("/api/saved-jobs/")
    assert resp.status_code == 401

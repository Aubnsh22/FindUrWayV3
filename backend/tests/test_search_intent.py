import pytest
from app.services.search_intent import parse_search_intent, matches_constraints
from app.services.arbeitnow_source import ArbeitnowSource, normalize
from app.services import arbeitnow_source


def test_prompt_constraints_and_link():
    intent = parse_search_intent("I know Python and SQL. Seeking a data engineering internship in Tangier.")
    assert intent.query == "data engineer"
    assert intent.cities == ("tangier",)
    assert intent.opportunity_type == "internship"
    assert "linkedin.com/jobs/search/" in intent.linkedin_url()
    assert matches_constraints({"title": "Data Engineering Internship", "location": "Tangier"}, intent)
    assert not matches_constraints({"title": "Senior Data Engineer", "location": "Tangier"}, intent)
    assert not matches_constraints({"title": "Data Engineering Internship", "location": "Rabat"}, intent)
    requested = parse_search_intent("I worked as a data engineer in Casablanca. I am looking for a data scientist internship in Tangier.")
    assert requested.query == "data scientist"
    assert requested.cities == ("tangier",)
    other_field = parse_search_intent("I am a student seeking a marketing internship in Berlin.")
    assert other_field.query == "marketing"
    assert other_field.opportunity_type == "internship"


@pytest.mark.asyncio
async def test_arbeitnow_filters_and_preserves_source(monkeypatch):
    rows = [
        {"slug": "python-stage", "title": "Data Engineer Praktikum", "company_name": "Example",
         "description": "<p>Python &amp; SQL pipelines</p>", "location": "Berlin", "tags": ["Data"],
         "job_types": ["Praktikum"], "url": "https://www.arbeitnow.com/jobs/python-stage", "created_at": 1700000000},
        {"slug": "senior", "title": "Senior Data Engineer", "company_name": "Example",
         "description": "<p>Python pipelines</p>", "location": "Berlin", "tags": ["Data"],
         "job_types": ["Full-time"], "url": "https://www.arbeitnow.com/jobs/senior", "created_at": 1700000000},
    ]

    class Response:
        def raise_for_status(self):
            pass
        def json(self):
            return {"data": rows}

    async def fake_request(*args, **kwargs):
        return Response()

    monkeypatch.setattr(arbeitnow_source, "request_with_backoff", fake_request)
    results = await ArbeitnowSource().fetch_jobs("data engineer", opportunity_type="internship")
    assert len(results) == 1
    assert results[0]["source"] == "arbeitnow"
    assert results[0]["opportunity_type"] == "internship"
    assert results[0]["description"] == "Python & SQL pipelines"
    assert results[0]["url"].startswith("https://www.arbeitnow.com/")

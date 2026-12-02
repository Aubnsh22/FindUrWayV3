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


@pytest.mark.parametrize("prompt,role,city", [
    ("Je cherche un stage PFE en ingénierie des données à Casablanca pour six mois.", "data engineer", "casablanca"),
    ("Bghit stage f data engineering f Casa, ma ykounch kaytlb experience.", "data engineer", "casablanca"),
    ("أبحث عن تدريب في هندسة البيانات في الرباط", "data engineer", "rabat"),
    ("3tini les offres PFE f Fès en intelligence artificielle", "machine learning engineer", "fes"),
])
def test_multilingual_moroccan_intent(prompt, role, city):
    intent = parse_search_intent(prompt)
    assert intent.query == role
    assert city in intent.cities
    assert intent.opportunity_type == "internship"


def test_pfe_paid_and_seniority_are_hard_constraints():
    intent = parse_search_intent("Je cherche un stage PFE rémunéré junior à Rabat en data engineering")
    assert intent.pfe_only and intent.paid_only and intent.exclude_senior
    assert matches_constraints({"title": "Stage PFE Data Engineer rémunéré", "location": "Rabat", "opportunity_type": "internship"}, intent)
    assert not matches_constraints({"title": "Senior Stage PFE Data Engineer rémunéré", "location": "Rabat", "opportunity_type": "internship"}, intent)
    assert not matches_constraints({"title": "Stage PFE Data Engineer", "location": "Rabat", "opportunity_type": "internship"}, intent)
    assert not matches_constraints({"title": "Stage PFE Data Engineer rémunéré", "location": "Casablanca", "opportunity_type": "internship"}, intent)


def test_exclude_unpaid_allows_unknown_with_unknown_status():
    intent = parse_search_intent("Find data engineering internships in Casablanca, excluding unpaid internships")
    assert intent.exclude_unpaid and not intent.paid_only
    assert not matches_constraints({"title": "Unpaid Data Engineering Internship", "location": "Casablanca"}, intent)
    assert matches_constraints({"title": "Data Engineering Internship", "location": "Casablanca"}, intent)


def test_generic_darija_pfe_search_keeps_role_open():
    intent = parse_search_intent("3tini les offres PFE li kaynin f Casablanca")
    assert intent.query == ""
    assert intent.cities == ("casablanca",)
    assert intent.pfe_only and intent.opportunity_type == "internship"


@pytest.mark.parametrize("prompt", [
    "Find internships in Morocco",
    "Find jobs in Morocco",
    "Bghit stage f Casa",
    "Je cherche un stage PFE a Rabat",
])
def test_generic_search_does_not_invent_software_role(prompt):
    assert parse_search_intent(prompt).query == ""


def test_unlisted_profession_is_retained():
    assert parse_search_intent("Find actuarial internships in Casablanca").query == "actuarial"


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

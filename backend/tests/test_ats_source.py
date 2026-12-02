"""Contract tests against official public ATS response shapes; no network needed."""
import asyncio
from types import SimpleNamespace

import pytest

from app.pipeline.contracts import validate_batch
from app.services.ats_source import ATSJobSource
from app.services.source_registry import get_source_registry


@pytest.mark.parametrize("provider,board,record", [
    ("greenhouse", "acme", {"id": 123, "title": "Stage PFE Data", "location": {"name": "Casablanca"}, "absolute_url": "https://boards.greenhouse.io/acme/jobs/123", "content": "<p>Python &amp; SQL</p>"}),
    ("lever", "acme", {"id": "uuid-1", "text": "Data Engineer", "categories": {"location": "Rabat", "team": "Data"}, "hostedUrl": "https://jobs.lever.co/acme/uuid-1", "descriptionPlain": "Kafka"}),
    ("ashby", "acme", {"title": "AI Intern", "location": "Casablanca", "jobUrl": "https://jobs.ashbyhq.com/acme/uuid-2", "descriptionPlain": "NLP", "employmentType": "Intern", "isListed": True}),
])
def test_ats_normalization_validates(provider, board, record):
    source = ATSJobSource(provider, board, "Acme")
    result = source._normalize(record)
    assert result and result["company"] == "Acme"
    assert result["url"] == record.get("absolute_url", record.get("hostedUrl", record.get("jobUrl")))
    valid, repaired, rejected = validate_batch([result], source.source_name)
    assert len(valid) + len(repaired) == 1
    assert not rejected


def test_ats_rejects_unlisted_and_off_domain_urls():
    ashby = ATSJobSource("ashby", "acme", "Acme")
    assert ashby._normalize({"title": "Private", "jobUrl": "https://jobs.ashbyhq.com/acme/a", "isListed": False}) is None
    assert ashby._normalize({"title": "Fake", "jobUrl": "https://evil.example/a"}) is None
    with pytest.raises(ValueError):
        ATSJobSource("lever", "../../evil", "Acme")


def test_lever_pagination_and_filter(monkeypatch):
    calls = []

    async def fake_request(client, method, url, **kwargs):
        calls.append(kwargs["params"]["skip"])
        skip = calls[-1]
        rows = [{"id": str(i), "text": "Data Engineer", "categories": {"location": "Casablanca"},
                 "hostedUrl": f"https://jobs.lever.co/acme/{i}"} for i in range(skip, skip + (100 if skip == 0 else 1))]
        return SimpleNamespace(json=lambda: rows)

    monkeypatch.setattr("app.services.ats_source.request_with_backoff", fake_request)
    jobs = asyncio.run(ATSJobSource("lever", "acme", "Acme").fetch_jobs("data", location="Casablanca", results_per_page=150))
    assert len(jobs) == 101
    assert calls == [0, 100]


def test_source_registry_separates_external_links(setup_db):
    sources = get_source_registry(setup_db)
    assert any(s["provider"] == "linkedin" and s["collection_status"] == "not_ingested" for s in sources)
    assert any(s["provider"] == "adzuna" and s["collection_status"] == "not_run" for s in sources)

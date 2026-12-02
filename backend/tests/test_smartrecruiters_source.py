import asyncio
from types import SimpleNamespace

import pytest

from app.pipeline.contracts import validate_batch
from app.services.smartrecruiters_source import SmartRecruitersSource


def _row(i, *, title="Stage PFE Data Engineer", country="ma"):
    return {
        "id": str(i), "name": title, "company": {"name": "Inetum"},
        "location": {"city": "Casablanca", "country": country, "fullLocation": "Casablanca, Morocco"},
        "releasedDate": "2026-12-01T10:00:00Z",
        "typeOfEmployment": {"id": "intern"},
    }


def test_smartrecruiters_normalizes_public_moroccan_posting():
    source = SmartRecruitersSource("Inetum2", "Inetum")
    detail = {
        "postingUrl": "https://jobs.smartrecruiters.com/Inetum2/123-stage-pfe",
        "jobAd": {"sections": {"jobDescription": {"text": "<p>Python &amp; SQL</p>"},
                               "qualifications": {"text": "<p>Master student</p>"}}},
    }
    job = source._normalize(_row(123), detail)
    assert job["description"] == "Python & SQL Master student"
    assert job["opportunity_type"] == "internship"
    valid, repaired, rejected = validate_batch([job], source.source_name)
    assert len(valid) + len(repaired) == 1 and not rejected
    assert source._normalize(_row(124, country="fr"), detail) is None
    assert source._normalize(_row(125), {"postingUrl": "https://evil.example/125"}) is None
    with pytest.raises(ValueError):
        SmartRecruitersSource("../bad", "Bad")


def test_smartrecruiters_pages_and_enriches(monkeypatch):
    seen_offsets = []
    details = []

    async def fake_request(client, method, url, **kwargs):
        if kwargs.get("params"):
            offset = kwargs["params"]["offset"]
            seen_offsets.append(offset)
            rows = [_row(i) for i in range(offset, offset + (100 if offset == 0 else 1))]
            return SimpleNamespace(json=lambda: {"content": rows})
        details.append(url)
        return SimpleNamespace(json=lambda: {"postingUrl": f"https://jobs.smartrecruiters.com/Inetum2/{url.rsplit('/', 1)[-1]}",
                                             "jobAd": {"sections": {"jobDescription": {"text": "Data pipelines"}}}})

    monkeypatch.setattr("app.services.smartrecruiters_source.request_with_backoff", fake_request)
    jobs = asyncio.run(SmartRecruitersSource("Inetum2", "Inetum").fetch_jobs("", results_per_page=150))
    assert len(jobs) == 101
    assert seen_offsets == [0, 100]
    assert len(details) == 101
    assert all(job["description"] == "Data pipelines" for job in jobs)

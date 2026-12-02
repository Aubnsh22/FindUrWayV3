"""Published Moroccan employer jobs via SmartRecruiters' documented Posting API."""
import asyncio
import html
import logging
import re
from typing import Dict, List
from urllib.parse import urlparse

import httpx

from app.services.base_source import BaseJobSource
from app.services.http_retry import request_with_backoff

logger = logging.getLogger(__name__)
COMPANY_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,79}$")
INTERNSHIP = re.compile(r"\b(intern(ship)?|stage|stagiaire|pfe|pfa|trainee)\b", re.I)


def _plain(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", value or ""))).strip()


class SmartRecruitersSource(BaseJobSource):
    def __init__(self, company_id: str, company_name: str, country: str = "ma"):
        if not COMPANY_TOKEN.fullmatch(company_id):
            raise ValueError("invalid SmartRecruiters company identifier")
        if country != "ma":
            raise ValueError("this configured adapter is restricted to Morocco")
        self.company_id, self.company_name, self.country = company_id, company_name.strip() or company_id, country
        self.base_url = f"https://api.smartrecruiters.com/v1/companies/{company_id}/postings"

    @property
    def source_name(self) -> str:
        return f"smartrecruiters_{self.company_id.lower()}"

    def _normalize(self, row: dict, detail: dict | None = None) -> Dict | None:
        detail = detail or {}
        job_id = row.get("id")
        title = row.get("name")
        location_data = row.get("location") or {}
        if (location_data.get("country") or "").casefold() != "ma":
            return None
        url = detail.get("postingUrl") or f"https://jobs.smartrecruiters.com/{self.company_id}/{job_id}"
        parsed = urlparse(url)
        if not job_id or not title or parsed.scheme != "https" or parsed.hostname != "jobs.smartrecruiters.com":
            return None
        sections = ((detail.get("jobAd") or {}).get("sections") or {})
        description = " ".join(filter(None, (_plain((sections.get(key) or {}).get("text") or "") for key in ("jobDescription", "qualifications", "additionalInformation"))))
        type_id = (row.get("typeOfEmployment") or {}).get("id", "")
        is_intern = bool(INTERNSHIP.search(title)) or "intern" in type_id.casefold()
        return {
            "job_id": str(job_id), "title": _plain(title),
            "company": (row.get("company") or {}).get("name") or self.company_name,
            "location": _plain(location_data.get("fullLocation") or location_data.get("city") or "Morocco"),
            "description": description[:10000],
            "category": (row.get("function") or {}).get("label") or "",
            "url": url, "source": self.source_name, "created": row.get("releasedDate"),
            "opportunity_type": "internship" if is_intern else "job",
            "salary_min": None, "salary_max": None, "is_demo": False,
        }

    async def fetch_jobs(self, query: str, **kwargs) -> List[Dict]:
        limit = min(max(int(kwargs.get("results_per_page", 100)), 1), 500)
        rows: List[dict] = []
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=False) as client:
            for offset in range(0, 500, 100):
                params = {"country": "ma", "destination": "PUBLIC", "limit": 100, "offset": offset}
                if query:
                    params["q"] = query
                response = await request_with_backoff(client, "GET", self.base_url, params=params)
                payload = response.json()
                page = payload.get("content", [])
                if not isinstance(page, list):
                    raise ValueError("invalid SmartRecruiters feed response")
                rows.extend(page)
                if len(rows) >= limit or len(page) < 100:
                    break
            selected = []
            wanted_type = kwargs.get("opportunity_type")
            wanted_location = (kwargs.get("location") or "").casefold().strip()
            for row in rows[:limit]:
                job = self._normalize(row)
                if not job:
                    continue
                if wanted_type in {"job", "internship"} and job["opportunity_type"] != wanted_type:
                    continue
                if wanted_location and wanted_location not in job["location"].casefold():
                    continue
                selected.append((row, job))

            # Details include descriptions; list responses do not. Bound concurrent
            # requests to respect the provider and keep an individual failure local.
            semaphore = asyncio.Semaphore(3)

            async def enrich(row: dict, job: Dict) -> Dict:
                async with semaphore:
                    try:
                        response = await request_with_backoff(client, "GET", f"{self.base_url}/{row['id']}")
                        return self._normalize(row, response.json()) or job
                    except (httpx.HTTPError, ValueError, KeyError) as exc:
                        logger.warning("smartrecruiters_detail_failed source=%s error_type=%s", self.source_name, type(exc).__name__)
                        return job

            return await asyncio.gather(*(enrich(row, job) for row, job in selected))

    async def fetch_jobs_multi_category(self, categories: List[str], results_per_category: int = 10) -> List[Dict]:
        return await self.fetch_jobs("", results_per_page=min(len(categories) * results_per_category, 500))

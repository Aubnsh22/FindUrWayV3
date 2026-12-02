"""Read published employer jobs from documented public ATS posting APIs.

Board identifiers are operator configured. User input never becomes a network host.
"""
import html
import re
from typing import Dict, List
from urllib.parse import urlparse

import httpx

from app.services.base_source import BaseJobSource
from app.services.http_retry import request_with_backoff


BOARD_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,79}$")
INTERNSHIP = re.compile(r"\b(intern(ship)?|stage|stagiaire|pfe|pfa|trainee)\b", re.I)


def _plain(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", value or ""))).strip()


def _valid_link(value: str, hosts: tuple[str, ...]) -> bool:
    parsed = urlparse(value or "")
    return parsed.scheme == "https" and parsed.hostname in hosts


class ATSJobSource(BaseJobSource):
    """One employer board on Greenhouse, Lever or Ashby."""

    def __init__(self, provider: str, board: str, company: str):
        if provider not in {"greenhouse", "lever", "ashby"}:
            raise ValueError("unsupported ATS provider")
        if not BOARD_TOKEN.fullmatch(board):
            raise ValueError("invalid ATS board identifier")
        self.provider, self.board, self.company = provider, board, company.strip() or board

    @property
    def source_name(self) -> str:
        return f"{self.provider}_{self.board.lower()}"

    def _normalize(self, raw: dict) -> Dict | None:
        if self.provider == "greenhouse":
            job_id, title = raw.get("id"), raw.get("title")
            url = raw.get("absolute_url") or ""
            hosts = ("boards.greenhouse.io", "job-boards.greenhouse.io")
            location = (raw.get("location") or {}).get("name") or ""
            description = raw.get("content") or ""
            published = None  # updated_at is not a publication timestamp.
            category = ", ".join(d.get("name", "") for d in raw.get("departments", [])[:2])
        elif self.provider == "lever":
            job_id, title = raw.get("id"), raw.get("text")
            url = raw.get("hostedUrl") or ""
            hosts = ("jobs.eu.lever.co", "jobs.lever.co")
            location = (raw.get("categories") or {}).get("location") or ""
            description = raw.get("descriptionPlain") or raw.get("description") or ""
            published = None  # createdAt is not always publication time.
            category = (raw.get("categories") or {}).get("team") or ""
        else:
            title = raw.get("title")
            url = raw.get("jobUrl") or ""
            hosts = ("jobs.ashbyhq.com",)
            # The public Ashby feed documents a URL, but no stable ID. A board-local
            # URL path is the durable reference across repeated polls.
            job_id = urlparse(url).path.strip("/")
            location = raw.get("location") or ""
            description = raw.get("descriptionPlain") or raw.get("descriptionHtml") or ""
            published = raw.get("publishedAt")
            category = raw.get("department") or ""
            if raw.get("isListed") is False:
                return None
        if not job_id or not title or not _valid_link(url, hosts):
            return None
        return {
            "job_id": f"{self.board}:{job_id}", "title": _plain(title),
            "company": self.company, "location": _plain(location),
            "description": _plain(description)[:10000], "category": _plain(category),
            "url": url, "source": self.source_name, "created": published,
            "opportunity_type": "internship" if INTERNSHIP.search(title) or raw.get("employmentType") == "Intern" else "job",
            "salary_min": None, "salary_max": None, "is_demo": False,
        }

    async def fetch_jobs(self, query: str, **kwargs) -> List[Dict]:
        limit = min(max(int(kwargs.get("results_per_page", 100)), 1), 500)
        if self.provider == "greenhouse":
            url = f"https://boards-api.greenhouse.io/v1/boards/{self.board}/jobs"
            params = {"content": "true"}
        elif self.provider == "lever":
            url = f"https://api.lever.co/v0/postings/{self.board}"
            params = {"mode": "json", "limit": 100}
        else:
            url = f"https://api.ashbyhq.com/posting-api/job-board/{self.board}"
            params = {"includeCompensation": "false"}
        results: List[Dict] = []
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=False) as client:
            for page in range(5):
                if self.provider == "lever":
                    params["skip"] = page * 100
                response = await request_with_backoff(client, "GET", url, params=params)
                payload = response.json()
                rows = payload if self.provider == "lever" else payload.get("jobs", [])
                if not isinstance(rows, list):
                    raise ValueError("invalid ATS feed response")
                for raw in rows:
                    if not isinstance(raw, dict):
                        continue
                    job = self._normalize(raw)
                    if not job:
                        continue
                    if kwargs.get("opportunity_type") in {"internship", "job"} and job["opportunity_type"] != kwargs["opportunity_type"]:
                        continue
                    location = kwargs.get("location", "").casefold().strip()
                    if location and location not in job["location"].casefold():
                        continue
                    terms = re.findall(r"[\w+#.]+", query.casefold())
                    haystack = f"{job['title']} {job['category']} {job['description']}".casefold()
                    if terms and not any(term in haystack for term in terms):
                        continue
                    results.append(job)
                    if len(results) >= limit:
                        return results
                if self.provider != "lever" or len(rows) < 100:
                    break
        return results

    async def fetch_jobs_multi_category(self, categories: List[str], results_per_category: int = 10) -> List[Dict]:
        # A board poll already contains all published jobs.
        return await self.fetch_jobs("", results_per_page=min(len(categories) * results_per_category, 500))

"""Public Arbeitnow job feed; listings always link back to Arbeitnow."""
import html
import re
from time import monotonic
from datetime import datetime, timezone
from typing import Dict, List
import httpx
from app.services.base_source import BaseJobSource
from app.services.http_retry import request_with_backoff

API_URL = "https://www.arbeitnow.com/api/job-board-api"
_PAGE_CACHE: dict[int, tuple[float, list[dict]]] = {}
INTERNSHIP_TERMS = re.compile(r"\b(intern(ship)?|trainee|praktik(um|ant|antin)?|stage|stagiaire|werkstudent)\b", re.I)


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", value or ""))).strip()


def is_internship(job: Dict) -> bool:
    return bool(INTERNSHIP_TERMS.search(" ".join([job.get("title", ""), *job.get("job_types", [])])))


def normalize(job: Dict) -> Dict:
    created = job.get("created_at")
    return {
        "job_id": str(job.get("slug") or ""),
        "title": clean_text(job.get("title", "")),
        "company": clean_text(job.get("company_name", "")) or "Unknown",
        "location": clean_text(job.get("location", "")) or ("Remote" if job.get("remote") else "Unknown"),
        "description": clean_text(job.get("description", ""))[:4000],
        "salary_min": None, "salary_max": None,
        "category": ", ".join(job.get("tags", [])[:3]),
        "url": job.get("url", ""),
        "source": "arbeitnow",
        "created": datetime.fromtimestamp(created, tz=timezone.utc).isoformat() if isinstance(created, (int, float)) else None,
        "opportunity_type": "internship" if is_internship(job) else "job",
        "is_demo": False,
    }


class ArbeitnowSource(BaseJobSource):
    @property
    def source_name(self) -> str:
        return "arbeitnow"

    async def fetch_jobs(self, query: str, **kwargs) -> List[Dict]:
        limit = min(int(kwargs.get("results_per_page", 20)), 100)
        opportunity_type = kwargs.get("opportunity_type", "any")
        location = str(kwargs.get("location", "")).casefold().strip()
        terms = [term for term in re.findall(r"[\w+#.]+", query.lower()) if term not in {"job", "jobs", "internship", "intern", "stage", "role", "position"}]
        if "frontend" in terms or "backend" in terms:
            terms = [term for term in terms if term != "developer"]
        result = []
        seen = set()
        async with httpx.AsyncClient(timeout=20.0) as client:
            for page in range(1, 4 if query else 2):
                cached = _PAGE_CACHE.get(page)
                if cached and monotonic() - cached[0] < 300:
                    records = cached[1]
                else:
                    response = await request_with_backoff(client, "GET", API_URL, params={"page": page})
                    response.raise_for_status()
                    records = response.json().get("data", [])
                    _PAGE_CACHE[page] = (monotonic(), records)
                for raw in records:
                    slug = raw.get("slug")
                    if not slug or slug in seen or not raw.get("title") or not raw.get("url", "").startswith("https://www.arbeitnow.com/"):
                        continue
                    seen.add(slug)
                    internship = is_internship(raw)
                    if opportunity_type == "internship" and not internship:
                        continue
                    if opportunity_type == "job" and internship:
                        continue
                    if location and location not in str(raw.get("location", "")).casefold():
                        continue
                    if terms:
                        title = clean_text(raw.get("title", "")).lower()
                        tags = " ".join(raw.get("tags", [])).lower()
                        description = clean_text(raw.get("description", ""))[:500].lower()
                        hits = sum(term in title for term in terms)
                        if not hits or (len(terms) > 1 and not all(term in f"{title} {tags} {description}" for term in terms)):
                            continue
                    result.append(normalize(raw))
                    if len(result) >= limit:
                        break
                if len(result) >= limit or not records:
                    break
        return result

    async def fetch_jobs_multi_category(self, categories: List[str], results_per_category: int = 10) -> List[Dict]:
        # One feed request is shared across categories; avoid refetching 300 rows per category.
        return await self.fetch_jobs("", results_per_page=min(len(categories) * results_per_category, 100))

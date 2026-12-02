import asyncio
import logging
from time import monotonic
from typing import List, Dict, Optional
from app.services.base_source import BaseJobSource
from app.services.adzuna_source import AdzunaSource
from app.services.france_travail_service import FranceTravailService
from app.config import get_settings

logger = logging.getLogger(__name__)
_SEARCH_CACHE: dict[tuple, tuple[float, list[dict]]] = {}
_SEARCH_INFLIGHT: dict[tuple, asyncio.Task] = {}
SEARCH_CACHE_SECONDS = 300

SEARCH_QUERIES = {
    "Data Science": "data scientist",
    "AI / Machine Learning": "machine learning engineer",
    "Data Analytics": "data analyst",
    "Business Intelligence": "business intelligence",
    "Software Engineering": "software engineer",
    "Data Engineering": "data engineer",
}


class JobSourceManager:
    """Aggregates job listings from all configured sources."""

    def __init__(self):
        self._sources: List[BaseJobSource] = []
        self._register_sources()

    def _register_sources(self):
        self._sources.append(AdzunaSource())
        self._sources.append(FranceTravailService())
        if get_settings().ARBEITNOW_ENABLED:
            from app.services.arbeitnow_source import ArbeitnowSource
            self._sources.append(ArbeitnowSource())
        boards = get_settings().ATS_BOARDS.strip()
        if boards:
            from app.services.ats_source import ATSJobSource
            for entry in boards.split(";"):
                parts = entry.strip().split(":", 2)
                if len(parts) != 3:
                    raise ValueError("ATS_BOARDS entries must be provider:board:company")
                self._sources.append(ATSJobSource(*parts))
        companies = get_settings().SMARTRECRUITERS_COMPANIES.strip()
        if companies:
            from app.services.smartrecruiters_source import SmartRecruitersSource
            for entry in companies.split(";"):
                parts = entry.strip().split(":", 1)
                if len(parts) != 2:
                    raise ValueError("SMARTRECRUITERS_COMPANIES entries must be identifier:company")
                self._sources.append(SmartRecruitersSource(*parts))

    @property
    def sources(self) -> List[BaseJobSource]:
        return list(self._sources)

    def get_source_names(self) -> List[str]:
        return [s.source_name for s in self._sources]

    async def fetch_all(self, query: str = "", **kwargs) -> List[Dict]:
        """Fetch in parallel, coalescing concurrent requests for the same intent."""
        key = (query.casefold().strip(), tuple(sorted((k, str(v)) for k, v in kwargs.items())),
               tuple(self.get_source_names()))
        cached = _SEARCH_CACHE.get(key)
        if cached and monotonic() - cached[0] < SEARCH_CACHE_SECONDS:
            return [dict(row) for row in cached[1]]
        task_key = (id(asyncio.get_running_loop()), key)
        task = _SEARCH_INFLIGHT.get(task_key)
        if task is None:
            task = asyncio.create_task(self._fetch_all_uncached(query, **kwargs))
            _SEARCH_INFLIGHT[task_key] = task
        try:
            jobs = await asyncio.wait_for(asyncio.shield(task), timeout=25)
            if len(_SEARCH_CACHE) >= 256:
                oldest = min(_SEARCH_CACHE, key=lambda item: _SEARCH_CACHE[item][0])
                _SEARCH_CACHE.pop(oldest, None)
            _SEARCH_CACHE[key] = (monotonic(), jobs)
            return [dict(row) for row in jobs]
        finally:
            if task.done():
                _SEARCH_INFLIGHT.pop(task_key, None)

    async def _fetch_all_uncached(self, query: str, **kwargs) -> List[Dict]:
        semaphore = asyncio.Semaphore(4)

        async def bounded(source):
            async with semaphore:
                return await asyncio.wait_for(source.fetch_jobs(query=query, **kwargs), timeout=20)

        results = await asyncio.gather(*(bounded(source) for source in self._sources), return_exceptions=True)
        all_jobs = []
        for source, result in zip(self._sources, results):
            if isinstance(result, Exception):
                logger.warning("source_search_failed source=%s error_type=%s", source.source_name, type(result).__name__)
                continue
            all_jobs.extend(result)
        return self._deduplicate(all_jobs)

    async def fetch_all_categories(
        self, categories: List[str] = None, results_per_category: int = 10
    ) -> List[Dict]:
        """Fetch jobs across all categories from all sources."""
        if categories is None:
            categories = list(SEARCH_QUERIES.keys())
        tasks = [
            s.fetch_jobs_multi_category(categories, results_per_category)
            for s in self._sources
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        all_jobs = []
        for source, result in zip(self._sources, results):
            if isinstance(result, Exception):
                logger.error(f"{source.source_name} multi-category failed: {result}")
                continue
            all_jobs.extend(result)
        return self._deduplicate(all_jobs)

    async def fetch_by_category(
        self, category: str, results_per_page: int = 20
    ) -> List[Dict]:
        """Fetch jobs for a specific category from all sources."""
        query = SEARCH_QUERIES.get(category, category)
        jobs = await self.fetch_all(query=query, results_per_page=results_per_page)
        for job in jobs:
            job["category"] = category
        return jobs

    def _deduplicate(self, jobs: List[Dict]) -> List[Dict]:
        seen = set()
        unique = []
        for job in jobs:
            jid = (job.get("source", ""), job.get("job_id", ""))
            if jid not in seen:
                seen.add(jid)
                unique.append(job)
        return unique

    @staticmethod
    async def fetch_from_adzuna_direct(
        query: str = "data science",
        results_per_page: int = 15,
    ) -> List[Dict]:
        """Direct access to adzuna for backward compatibility."""
        from app.services.adzuna_service import fetch_jobs_from_adzuna
        return await fetch_jobs_from_adzuna(query=query, results_per_page=results_per_page)

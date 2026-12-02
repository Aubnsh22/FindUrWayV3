"""Bounded LangGraph retrieval workflow. Database access stays in trusted nodes."""
import asyncio
import logging
from typing import TypedDict
from urllib.parse import urlsplit

from langgraph.graph import END, START, StateGraph
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.db_models import JobListing
from app.pipeline.ingest import ingest_records
from app.services.assistant_intent import SearchFilters, extract_llm_role, merge_turn
from app.services.bm25 import bm25_scores
from app.services.job_source_manager import JobSourceManager
from app.services.search_intent import CITY_ALIASES, fold, matches_constraints

logger = logging.getLogger(__name__)

# Conservative title aliases widen recall across English and French without
# treating different professions (for example, data analysis and engineering)
# as interchangeable skills.
ROLE_TITLE_TERMS = {
    "data engineer": ("data engineer", "data engineering", "ingénieur data", "ingénieur données"),
    "data scientist": ("data scientist", "data science", "science des données"),
    "data analyst": ("data analyst", "data analysis", "analyste de données"),
    "machine learning engineer": ("machine learning", "ML engineer", "AI engineer", "AI research", "intelligence artificielle", "NLP engineer"),
    "devops engineer": ("devops", "site reliability", "SRE"),
    "backend developer": ("backend", "back-end", "développeur back"),
    "frontend developer": ("frontend", "front-end", "développeur front"),
}


class SearchState(TypedDict, total=False):
    message: str
    previous_filters: dict
    filters: dict
    allow_external: bool
    profile_skills: list[str]
    local_jobs: list[dict]
    external_jobs: list[dict]
    jobs: list[dict]
    trace: list[dict]
    external_searched: bool
    external_error: bool
    model_used: bool


def _row(job: JobListing) -> dict:
    return {
        "job_id": job.job_id, "title": job.title, "company": job.company,
        "location": job.location, "description": job.description,
        "source": job.source, "url": job.url, "skills": job.skills or [],
        "opportunity_type": job.opportunity_type, "salary_min": job.salary_min,
        "salary_max": job.salary_max, "category": job.category,
        "published_at": job.published_at.isoformat() if job.published_at else None,
        "listing_status": job.listing_status,
    }


def _canonical_url(url: str) -> tuple[str, str] | None:
    parsed = urlsplit(url or "")
    if parsed.scheme != "https" or not parsed.hostname:
        return None
    return parsed.hostname.casefold(), parsed.path.rstrip("/").casefold()


def build_search_graph(db: Session):
    """Compile a graph per request so a DB session never enters checkpoint state."""
    async def understand(state: SearchState) -> SearchState:
        previous = SearchFilters.model_validate(state["previous_filters"]) if state.get("previous_filters") else None
        llm_role = await extract_llm_role(state["message"])
        filters = merge_turn(state["message"], previous, llm_role)
        return {"filters": filters.model_dump(), "model_used": llm_role is not None,
                "trace": [{"node": "understand", "language": filters.language, "model_used": llm_role is not None}]}

    def local_retrieve(state: SearchState) -> SearchState:
        filters = SearchFilters.model_validate(state["filters"])
        query = db.query(JobListing).filter(JobListing.is_demo.is_(False), JobListing.listing_status != "expired")
        if filters.opportunity_type != "any":
            query = query.filter(JobListing.opportunity_type == filters.opportunity_type)
        if len(filters.cities) == 1:
            aliases = CITY_ALIASES.get(fold(filters.cities[0]), (filters.cities[0],))
            query = query.filter(or_(*(JobListing.location.ilike(f"%{alias}%") for alias in aliases)))
        if filters.query:
            terms = ROLE_TITLE_TERMS.get(filters.query, (filters.query,))
            predicate = [JobListing.title.ilike(f"%{term}%") for term in terms]
            predicate.append(JobListing.description.ilike(f"%{filters.query}%"))
            query = query.filter(or_(*predicate))
        rows = query.order_by(JobListing.fetched_at.desc()).limit(500).all()
        jobs = [_row(row) for row in rows if matches_constraints(_row(row), filters.as_intent())]
        return {"local_jobs": jobs, "trace": state["trace"] + [{"node": "local_retrieve", "count": len(jobs)}]}

    def route_after_local(state: SearchState) -> str:
        filters = SearchFilters.model_validate(state["filters"])
        threshold = 5 if filters.pfe_only else 10
        return "external_retrieve" if state.get("allow_external", True) and len(state["local_jobs"]) < threshold else "rank"

    async def external_retrieve(state: SearchState) -> SearchState:
        filters = SearchFilters.model_validate(state["filters"])
        discovered: list[dict] = []
        failed = False
        try:
            raw = await JobSourceManager().fetch_all(
                query=filters.query, location="", opportunity_type=filters.opportunity_type,
                results_per_page=50,
            )
            for source in {item.get("source") for item in raw if item.get("source") and not item.get("is_demo")}:
                records = [item for item in raw if item.get("source") == source and not item.get("is_demo")]
                ingest_records(db, records, source)
            discovered = [item for item in raw if not item.get("is_demo") and matches_constraints(item, filters.as_intent())]
        except Exception as exc:
            failed = True
            logger.warning("assistant_external_failed error_type=%s", type(exc).__name__)
        return {"external_jobs": discovered, "external_searched": True, "external_error": failed,
                "trace": state["trace"] + [{"node": "external_retrieve", "count": len(discovered), "failed": failed}]}

    def rank(state: SearchState) -> SearchState:
        filters = SearchFilters.model_validate(state["filters"])
        merged: list[dict] = []
        seen_ids: set[str] = set()
        seen_urls: dict[tuple[str, str], dict] = {}
        for original in state.get("local_jobs", []) + state.get("external_jobs", []):
            job = dict(original)
            source = job.get("source", "")
            identifier = str(job.get("job_id") or "")
            if source and not identifier.startswith(f"{source}:"):
                identifier = f"{source}:{identifier}"
            if not identifier or identifier in seen_ids:
                continue
            seen_ids.add(identifier)
            job["job_id"] = identifier
            reference = {"source": source, "url": job.get("url", "")}
            canonical = _canonical_url(job.get("url", ""))
            if canonical and canonical in seen_urls:
                seen_urls[canonical]["source_references"].append(reference)
                continue
            job["source_references"] = [reference] if reference["url"] else []
            merged.append(job)
            if canonical:
                seen_urls[canonical] = job
        query = filters.query or state["message"]
        texts = [f"{job.get('title', '')} {job.get('category', '')} {job.get('description', '')[:1500]}" for job in merged]
        scores = bm25_scores(query, texts)
        profile_skills = {fold(skill) for skill in state.get("profile_skills", [])}
        for job, score in zip(merged, scores):
            job_skills = {fold(skill) for skill in job.get("skills", [])}
            matching = sorted(profile_skills & job_skills)
            job["matching_skills"] = matching
            # A skill mention is not necessarily a required qualification.
            job["skills_not_seen_in_profile"] = sorted(job_skills - profile_skills)[:12] if profile_skills else []
            job["relevance_score"] = round(min(100.0, 85 * score + min(len(matching), 3) * 5), 1)
            job["explanation"] = (
                f"{job['title']} at {job['company']} is listed in {job['location']} by {job['source']}."
                + (f" Your saved profile lists {', '.join(matching)}." if matching else "")
            )
        merged.sort(key=lambda job: (job["relevance_score"], job.get("published_at") or ""), reverse=True)
        return {"jobs": merged[:20], "external_searched": state.get("external_searched", False),
                "trace": state["trace"] + [{"node": "rank", "candidates": len(merged), "returned": min(len(merged), 20)}]}

    graph = StateGraph(SearchState)
    graph.add_node("understand", understand)
    graph.add_node("local_retrieve", local_retrieve)
    graph.add_node("external_retrieve", external_retrieve)
    graph.add_node("rank", rank)
    graph.add_edge(START, "understand")
    graph.add_edge("understand", "local_retrieve")
    graph.add_conditional_edges("local_retrieve", route_after_local, {"external_retrieve": "external_retrieve", "rank": "rank"})
    graph.add_edge("external_retrieve", "rank")
    graph.add_edge("rank", END)
    return graph.compile()


async def run_search_graph(db: Session, *, message: str, previous_filters: dict | None = None,
                           profile_skills: list[str] | None = None, allow_external: bool = True) -> SearchState:
    graph = build_search_graph(db)
    return await asyncio.wait_for(graph.ainvoke({
        "message": message, "previous_filters": previous_filters or {},
        "profile_skills": profile_skills or [], "allow_external": allow_external,
    }, {"recursion_limit": 8}), timeout=30)

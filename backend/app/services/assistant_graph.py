"""Bounded LangGraph retrieval workflow. Database access stays in trusted nodes."""
import asyncio
import logging
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.db_models import JobListing
from app.pipeline.ingest import ingest_records
from app.services.assistant_intent import SearchFilters, extract_llm_role, merge_turn
from app.services.bm25 import bm25_scores
from app.services.job_source_manager import JobSourceManager
from app.services.search_quality import ROLE_TERMS, broader_suggestions, city_priority, deduplicate_jobs, role_matches
from app.services.search_intent import CITY_ALIASES, fold, matches_constraints

logger = logging.getLogger(__name__)

class SearchState(TypedDict, total=False):
    message: str
    previous_filters: dict
    filters: dict
    allow_external: bool
    profile_skills: list[str]
    local_jobs: list[dict]
    external_jobs: list[dict]
    jobs: list[dict]
    suggestions: list[dict]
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
            terms = ROLE_TERMS.get(filters.query, (filters.query,))
            predicate = [column.ilike(f"%{term}%") for term in terms if len(term) > 2
                         for column in (JobListing.title, JobListing.description)]
            if filters.query == "machine learning engineer":
                predicate.extend((JobListing.title.ilike("AI %"), JobListing.title.ilike("% AI %"),
                                  JobListing.description.ilike("% AI %")))
            if predicate:
                query = query.filter(or_(*predicate))
        rows = query.order_by(JobListing.fetched_at.desc()).limit(1000).all()
        jobs = [_row(row) for row in rows if matches_constraints(_row(row), filters.as_intent())
                and role_matches(_row(row), filters.query)]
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
            discovered = [item for item in raw if not item.get("is_demo")
                          and matches_constraints(item, filters.as_intent()) and role_matches(item, filters.query)]
        except Exception as exc:
            failed = True
            logger.warning("assistant_external_failed error_type=%s", type(exc).__name__)
        return {"external_jobs": discovered, "external_searched": True, "external_error": failed,
                "trace": state["trace"] + [{"node": "external_retrieve", "count": len(discovered), "failed": failed}]}

    def rank(state: SearchState) -> SearchState:
        filters = SearchFilters.model_validate(state["filters"])
        merged = deduplicate_jobs(state.get("local_jobs", []) + state.get("external_jobs", []))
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
        merged.sort(key=lambda job: (city_priority(job, filters.as_intent()), -job["relevance_score"],
                                     job.get("title", "").casefold()))
        suggestions = []
        if len(merged) < 5:
            nearby = db.query(JobListing).filter(JobListing.is_demo.is_(False),
                                                 JobListing.listing_status != "expired").limit(1500).all()
            suggestions = broader_suggestions([_row(row) for row in nearby] + state.get("external_jobs", []),
                                               filters.as_intent(), {job["job_id"] for job in merged})
        return {"jobs": merged[:20], "suggestions": suggestions,
                "external_searched": state.get("external_searched", False),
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

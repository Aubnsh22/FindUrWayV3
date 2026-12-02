"""Operational source catalog backed by ingestion runs and stored listing counts."""
from datetime import datetime, timezone
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.db_models import IngestionRun, JobListing
from app.services.job_source_manager import JobSourceManager


SOURCE_METADATA = {
    "adzuna": ("job_api", "API credentials", "API search", "paged", "Configured account quota"),
    "france_travail": ("job_api", "OAuth credentials", "API search", "paged", "France Travail API terms"),
    "arbeitnow": ("public_feed", "none", "public JSON feed", "page", "Public feed; source links retained"),
    "greenhouse": ("employer_ats", "none", "public board API", "board snapshot", "Published jobs only"),
    "lever": ("employer_ats", "none", "public postings API", "skip/limit", "Published jobs only"),
    "ashby": ("employer_ats", "none", "public job posting API", "board snapshot", "Listed jobs only"),
    "smartrecruiters": ("employer_ats", "none", "public Posting API", "offset/limit", "Public Moroccan postings only"),
}


def get_source_registry(db: Session) -> list[dict]:
    counts = dict(db.query(JobListing.source, func.count(JobListing.id))
                  .filter(JobListing.is_demo.is_(False)).group_by(JobListing.source).all())
    sources = JobSourceManager().sources
    result = []
    for source in sources:
        name = source.source_name
        provider = name.split("_", 1)[0] if name.startswith(("greenhouse_", "lever_", "ashby_", "smartrecruiters_")) else name
        source_type, auth, method, pagination, restriction = SOURCE_METADATA[provider]
        latest = db.query(IngestionRun).filter(IngestionRun.source == name).order_by(IngestionRun.id.desc()).first()
        success = db.query(IngestionRun.finished_at).filter(
            IngestionRun.source == name, IngestionRun.status.in_(["success", "published"])
        ).order_by(IngestionRun.id.desc()).first()
        last_success = success[0] if success else None
        if last_success and last_success.tzinfo is None:
            last_success = last_success.replace(tzinfo=timezone.utc)
        age_hours = round((datetime.now(timezone.utc) - last_success).total_seconds() / 3600, 1) if last_success else None
        observed = [row[0] for row in db.query(JobListing.location).filter(
            JobListing.source == name, JobListing.is_demo.is_(False), JobListing.location != ""
        ).distinct().limit(30).all()]
        result.append({
            "name": name, "provider": provider, "source_type": source_type,
            "company": getattr(source, "company", getattr(source, "company_name", None)),
            "supported_countries": ["MA"] if provider == "smartrecruiters" else ["provider dependent"],
            "supported_cities": [], "observed_locations": observed,
            "supported_opportunity_types": ["job", "internship"],
            "authentication": auth, "integration_method": method,
            "rate_limit": restriction, "pagination": pagination,
            "collection_status": latest.status if latest else "not_run",
            "last_successful_execution": last_success.isoformat() if last_success else None,
            "listing_count": counts.get(name, 0), "freshness_hours": age_hours,
            "known_restrictions": restriction,
        })
    for name in ("LinkedIn", "Indeed"):
        result.append({
            "name": name.lower(), "provider": name.lower(), "source_type": "external_search_link",
            "company": None, "supported_countries": ["MA", "international"], "supported_cities": [],
            "observed_locations": [],
            "supported_opportunity_types": ["job", "internship"], "authentication": "external site",
            "integration_method": "direct link only", "rate_limit": "no collection",
            "pagination": "external site", "collection_status": "not_ingested",
            "last_successful_execution": None, "listing_count": 0, "freshness_hours": None,
            "known_restrictions": "Search links are not ingested listings",
        })
    return result

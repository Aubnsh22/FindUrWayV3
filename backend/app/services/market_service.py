"""Market metrics derived from stored listings, never invented counts."""
from collections import Counter
import re
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app.models.db_models import JobListing, IngestionRun, RejectedJob
from app.models.schemas import MarketInsight, SectorTrend, HiringHotspot, TrendingSkill, JobCategory
from app.services.skill_service import extract_skills


def get_market_metrics(db: Session) -> tuple[MarketInsight, list[TrendingSkill], list[JobCategory]]:
    all_listings = db.query(JobListing).all()
    listings = [job for job in all_listings if not job.is_demo and job.listing_status != "expired"]
    categories = Counter((job.category or "Other") for job in listings)
    sources = Counter(job.source for job in listings)
    locations = Counter((job.location or "Unknown").split(",")[0].strip() for job in listings)
    skills = Counter()
    for job in listings:
        found = job.skills or extract_skills(f"{job.title} {job.description}").technical_skills
        skills.update(set(s.lower() for s in found))
    metrics_origin = "job_listings"
    if db.get_bind().dialect.name == "postgresql":
        try:
            mart_job_count = db.execute(text("SELECT count(*) FROM analytics_v3.fct_job_market")).scalar_one()
            mart_rows = db.execute(text("SELECT skill_name, job_count FROM analytics_v3.mart_skill_demand")).all()
            if mart_job_count == len(listings) and (mart_rows or not listings):
                skills = Counter({name: count for name, count in mart_rows})
                metrics_origin = "dbt_mart_skill_demand"
        except SQLAlchemyError:
            db.rollback()
    synthetic_count = sum(job.is_demo for job in all_listings)
    status_counts = Counter(job.listing_status for job in listings)
    morocco = re.compile(r"morocco|maroc|casablanca|rabat|tanger|tangier|marrakech|agadir|fes|fez|meknes|oujda|tetouan|kenitra|mohammedia|nador|safi|settat|dakhla", re.I)
    moroccan_count = sum(bool(morocco.search(job.location or "")) for job in listings)
    origin = "stored_real" if listings else "no_real_listings"
    summary = f"{len(listings)} source-observed real listings ({status_counts['active']} active on last successful feed poll, {status_counts['stale']} stale, {status_counts['unknown']} unknown); {synthetic_count} synthetic records excluded. Coverage is a collected sample, not the complete market."
    latest = db.query(IngestionRun).order_by(IngestionRun.id.desc()).first()
    pipeline = {"last_status": latest.status if latest else "never_run",
                "last_source": latest.source if latest else None,
                "last_processed": latest.processed_count if latest else 0,
                "last_rejected": latest.rejected_count if latest else 0,
                "total_rejected": db.query(RejectedJob).count()}
    return (
        MarketInsight(
            trending_sectors=[SectorTrend(sector=name, growth_pct=0.0, demand_level=str(count), key_skills=[]) for name, count in categories.most_common(6)],
            most_demanded_skills=[name for name, _ in skills.most_common(10)],
            hiring_hotspots=[HiringHotspot(city=name, job_count=count) for name, count in locations.most_common(5)],
            market_summary=summary, total_jobs=len(listings), data_origin=origin,
            synthetic_count=synthetic_count, active_count=status_counts["active"],
            stale_count=status_counts["stale"], unknown_count=status_counts["unknown"],
            moroccan_count_approx=moroccan_count,
            internship_count=sum(job.opportunity_type == "internship" for job in listings),
            pfe_title_count=sum("pfe" in (job.title or "").casefold() for job in listings),
            jobs_by_source=dict(sources), pipeline_status=pipeline, metrics_origin=metrics_origin,
        ),
        [TrendingSkill(name=name, count=count, growth=0.0, category="Observed") for name, count in skills.most_common(20)],
        [JobCategory(name=name, count=count, tag=name.lower().replace(" ", "-")) for name, count in categories.most_common()],
    )

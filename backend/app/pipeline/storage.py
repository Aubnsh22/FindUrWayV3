"""Idempotent persistence shared by direct and Kafka ingestion."""
from datetime import datetime, timezone
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session
from app.models.db_models import JobListing
from app.pipeline.contracts import JobEvent


def persist_event(db: Session, event: JobEvent) -> bool:
    observed_at = event.ingested_at.replace(tzinfo=timezone.utc) if event.ingested_at.tzinfo is None else event.ingested_at
    status = "demo" if event.is_demo else ("unknown" if event.source == "fixture" else "active")
    values = dict(
        job_id=event.job_id, title=event.title, company=event.company,
        location=event.location, description=event.description,
        salary_min=event.salary_min, salary_max=event.salary_max,
        category=event.category, url=event.url, source=event.source,
        skills=event.skills, published_at=event.published_at, is_demo=event.is_demo,
        opportunity_type=event.opportunity_type,
        first_seen_at=observed_at, last_seen_at=observed_at,
        last_verified_at=observed_at if status == "active" else None,
        listing_status=status, missing_polls=0,
    )
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        statement = pg_insert(JobListing).values(**values).on_conflict_do_nothing(index_elements=["job_id"])
    elif dialect == "sqlite":
        statement = sqlite_insert(JobListing).values(**values).on_conflict_do_nothing(index_elements=["job_id"])
    else:
        raise RuntimeError(f"Unsupported database dialect: {dialect}")
    inserted = bool(db.execute(statement).rowcount)
    if not inserted:
        existing = db.query(JobListing).filter(JobListing.job_id == event.job_id).first()
        if existing is not None:
            previous = existing.last_seen_at
            if previous is None or previous.tzinfo is None:
                previous = previous.replace(tzinfo=timezone.utc) if previous else None
            if previous is None or observed_at > previous:
                existing.title, existing.description = event.title, event.description
                existing.company, existing.location = event.company, event.location
                existing.url, existing.skills = event.url, event.skills or existing.skills
                existing.salary_min, existing.salary_max = event.salary_min, event.salary_max
                existing.category, existing.published_at = event.category, event.published_at
                existing.opportunity_type = event.opportunity_type
                existing.last_seen_at = observed_at
                existing.last_verified_at = observed_at if status == "active" else existing.last_verified_at
                existing.listing_status = status
                existing.missing_polls = 0
    return inserted


def reconcile_complete_snapshot(db: Session, source: str, seen_ids: set[str], *, now: datetime | None = None) -> tuple[int, int]:
    """Age absent rows only after a successful, nonempty complete board poll.

    A second absent poll and at least 24 hours since last sighting are required
    to expire. This function must never run for failed or partial provider calls.
    """
    if not seen_ids:
        return (0, 0)
    now = now or datetime.now(timezone.utc)
    stale = expired = 0
    missing = db.query(JobListing).filter(
        JobListing.source == source, JobListing.is_demo.is_(False),
        JobListing.listing_status != "expired", ~JobListing.job_id.in_(seen_ids),
    ).all()
    for job in missing:
        job.missing_polls += 1
        last_seen = job.last_seen_at
        if last_seen and last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)
        if job.missing_polls >= 2 and last_seen and (now - last_seen).total_seconds() >= 86400:
            job.listing_status = "expired"
            expired += 1
        else:
            job.listing_status = "stale"
            stale += 1
    return stale, expired

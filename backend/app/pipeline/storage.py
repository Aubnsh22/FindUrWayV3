"""Idempotent persistence shared by direct and Kafka ingestion."""
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session
from app.models.db_models import JobListing
from app.pipeline.contracts import JobEvent


def persist_event(db: Session, event: JobEvent) -> bool:
    values = dict(
        job_id=event.job_id, title=event.title, company=event.company,
        location=event.location, description=event.description,
        salary_min=event.salary_min, salary_max=event.salary_max,
        category=event.category, url=event.url, source=event.source,
        skills=event.skills, published_at=event.published_at, is_demo=event.is_demo,
        opportunity_type=event.opportunity_type,
    )
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        statement = pg_insert(JobListing).values(**values).on_conflict_do_nothing(index_elements=["job_id"])
    elif dialect == "sqlite":
        statement = sqlite_insert(JobListing).values(**values).on_conflict_do_nothing(index_elements=["job_id"])
    else:
        raise RuntimeError(f"Unsupported database dialect: {dialect}")
    inserted = bool(db.execute(statement).rowcount)
    if not inserted and event.skills:
        existing = db.query(JobListing).filter(JobListing.job_id == event.job_id).first()
        if existing is not None and not existing.skills:
            existing.skills = event.skills
    return inserted

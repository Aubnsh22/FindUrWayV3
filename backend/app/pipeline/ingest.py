"""Scheduled collection, quality accounting and direct/event transport."""
import asyncio
import logging
from datetime import datetime, timezone
from time import perf_counter
from sqlalchemy.orm import Session
from app.config import get_settings
from app.database import SessionLocal, init_db
from app.models.db_models import IngestionRun, RejectedJob, JobListing
from app.pipeline.contracts import validate_batch
from app.pipeline.storage import persist_event, reconcile_complete_snapshot
from app.services.job_source_manager import JobSourceManager, SEARCH_QUERIES

logger = logging.getLogger(__name__)


def ingest_records(db: Session, records: list[dict], source: str, producer=None) -> IngestionRun:
    started = perf_counter()
    run = IngestionRun(source=source, status="running", processed_count=len(records))
    db.add(run)
    db.flush()
    try:
        valid, repaired, rejected = validate_batch(records, source)
        run.rejected_count = len(rejected)
        for raw, reason in rejected:
            db.add(RejectedJob(source=source, raw_payload=raw, reason=reason))
        for event in valid + repaired:
            if producer:
                producer.publish(event)
            elif persist_event(db, event):
                run.inserted_count += 1
            else:
                run.duplicate_count += 1
        if producer:
            producer.flush()
            run.status = "published"
        else:
            run.status = "success"
        run.finished_at = datetime.now(timezone.utc)
        run.duration_ms = round((perf_counter() - started) * 1000, 2)
        db.commit()
        logger.info("ingestion_run source=%s status=%s processed=%d inserted=%d duplicates=%d rejected=%d duration_ms=%.2f", source, run.status, run.processed_count, run.inserted_count, run.duplicate_count, run.rejected_count, run.duration_ms)
        return run
    except Exception as exc:
        db.rollback()
        failed = IngestionRun(source=source, status="failed", processed_count=len(records), error=str(exc)[:500], finished_at=datetime.now(timezone.utc), duration_ms=round((perf_counter() - started) * 1000, 2))
        db.add(failed)
        db.commit()
        logger.exception("ingestion failed source=%s", source)
        raise


async def collect_and_ingest() -> list[IngestionRun]:
    init_db()
    manager = JobSourceManager()
    settings = get_settings()
    producer = None
    if settings.INGESTION_TRANSPORT == "kafka":
        from app.pipeline.kafka_io import JobProducer
        producer = JobProducer(settings.KAFKA_BOOTSTRAP_SERVERS, settings.KAFKA_TOPIC)
    elif settings.INGESTION_TRANSPORT != "direct":
        raise ValueError("INGESTION_TRANSPORT must be direct or kafka")
    runs = []
    for source in manager.sources:
        records = []
        try:
            if source.source_name == "arbeitnow" or source.source_name.startswith(("greenhouse_", "lever_", "ashby_", "smartrecruiters_")):
                records = await source.fetch_jobs(query="", results_per_page=500)
            else:
                for category, query in SEARCH_QUERIES.items():
                    for record in await source.fetch_jobs(query=query, results_per_page=20):
                        records.append({**record, "category": category})
        except Exception as exc:
            logger.warning("source_collection_failed source=%s error_type=%s", source.source_name, type(exc).__name__)
            with SessionLocal() as db:
                run = IngestionRun(source=source.source_name, status="failed", processed_count=0,
                                   error=type(exc).__name__, finished_at=datetime.now(timezone.utc))
                db.add(run)
                db.commit()
                runs.append(run)
            continue
        with SessionLocal() as db:
            run = ingest_records(db, records, source.source_name, producer)
            runs.append(run)
            is_complete_board = source.source_name.startswith(("greenhouse_", "lever_", "ashby_", "smartrecruiters_")) and len(records) < 500
            if producer is None and is_complete_board and run.status == "success" and run.rejected_count == 0 and records:
                previous_count = db.query(JobListing).filter(
                    JobListing.source == source.source_name, JobListing.listing_status.in_(["active", "stale"])
                ).count()
                if len(records) >= max(1, previous_count // 2):
                    seen = {raw["job_id"] if str(raw["job_id"]).startswith(f"{source.source_name}:")
                            else f"{source.source_name}:{raw['job_id']}" for raw in records}
                    stale, expired = reconcile_complete_snapshot(db, source.source_name, seen)
                    db.commit()
                    logger.info("source_reconciliation source=%s stale=%d expired=%d", source.source_name, stale, expired)
                else:
                    logger.warning("source_reconciliation_skipped source=%s reason=unexpected_volume_drop", source.source_name)
    return runs


if __name__ == "__main__":
    asyncio.run(collect_and_ingest())

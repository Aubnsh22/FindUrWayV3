from app.models.db_models import JobListing, IngestionRun, RejectedJob
from app.pipeline.contracts import validate_batch
from app.pipeline.ingest import ingest_records
from app.pipeline.storage import reconcile_complete_snapshot
from datetime import datetime, timedelta, timezone


def test_contract_classifies_and_quarantines(setup_db):
    rows = [
        {"job_id": "fixture:1", "title": "Data Engineer", "company": "Example", "skills": ["Python", "python", "Spark"], "salary_min": 100, "salary_max": 200},
        {"job_id": "2", "title": " Analyst ", "skills": "SQL, Python"},
        {"job_id": "3", "title": "Bad Salary", "salary_min": 300, "salary_max": 100},
        {"job_id": "", "title": "Missing Identifier"},
    ]
    valid, repaired, rejected = validate_batch(rows, "fixture")
    assert len(valid) == 1
    assert len(repaired) == 1
    assert len(rejected) == 2
    assert valid[0].skills == ["python", "spark"]


def test_ingestion_replay_is_idempotent(setup_db):
    rows = [
        {"job_id": "1", "title": "Data Engineer", "company": "Example", "skills": ["Python"]},
        {"job_id": "bad", "title": "Bad Salary", "salary_min": 300, "salary_max": 100},
    ]
    first = ingest_records(setup_db, rows, "fixture")
    second = ingest_records(setup_db, rows, "fixture")
    assert (first.inserted_count, first.rejected_count) == (1, 1)
    assert (second.inserted_count, second.duplicate_count) == (0, 1)
    assert setup_db.query(JobListing).count() == 1
    assert setup_db.query(RejectedJob).count() == 2
    assert setup_db.query(IngestionRun).count() == 2


def test_internship_type_is_stored_and_invalid_type_is_rejected(setup_db):
    run = ingest_records(setup_db, [
        {"job_id": "stage-1", "title": "Data Engineering Internship", "company": "Example"},
        {"job_id": "bad-type", "title": "Data Engineer", "company": "Example", "opportunity_type": "volunteer"},
    ], "fixture")
    assert (run.inserted_count, run.rejected_count) == (1, 1)
    assert setup_db.query(JobListing).one().opportunity_type == "internship"


def test_freshness_requires_successful_complete_snapshot_and_two_absences(setup_db):
    ingest_records(setup_db, [{"job_id": "board:a", "title": "Data Engineer", "company": "Acme"},
                              {"job_id": "board:b", "title": "Data Analyst", "company": "Acme"}], "ashby_acme")
    a = setup_db.query(JobListing).filter_by(job_id="ashby_acme:board:a").one()
    a.last_seen_at = datetime.now(timezone.utc) - timedelta(days=2)
    setup_db.commit()
    seen = {"ashby_acme:board:b"}
    assert reconcile_complete_snapshot(setup_db, "ashby_acme", seen) == (1, 0)
    assert a.listing_status == "stale"
    assert reconcile_complete_snapshot(setup_db, "ashby_acme", seen) == (0, 1)
    assert a.listing_status == "expired"
    assert reconcile_complete_snapshot(setup_db, "ashby_acme", set()) == (0, 0)
    # A fresh sighting restores an expired listing; the same source ID is reused.
    ingest_records(setup_db, [{"job_id": "board:a", "title": "Data Engineer Updated", "company": "Acme"}], "ashby_acme")
    setup_db.refresh(a)
    assert a.listing_status == "active"
    assert a.missing_polls == 0
    assert a.title == "Data Engineer Updated"

from app.pipeline.contracts import JobEvent
from app.pipeline.ingest import ingest_records
from app.models.db_models import JobListing
from app.pipeline import kafka_io


def test_producer_keys_and_serializes_event(monkeypatch):
    sent = []

    class FakeProducer:
        def __init__(self, config):
            assert config["enable.idempotence"] is True

        def produce(self, topic, key, value, callback):
            sent.append((topic, key, value))
            callback(None, None)

        def poll(self, timeout):
            return 0

        def flush(self, timeout):
            return 0

    monkeypatch.setattr(kafka_io, "Producer", FakeProducer)
    producer = kafka_io.JobProducer("broker:9092", "jobs")
    event = JobEvent(job_id="fixture:1", source="fixture", source_job_id="1", title="Data Engineer")
    producer.publish(event)
    producer.flush()
    assert sent[0][0:2] == ("jobs", "fixture:1")
    assert JobEvent.model_validate_json(sent[0][2]) == event


def test_publish_mode_does_not_write_before_consumption(setup_db):
    class FakePublisher:
        def __init__(self):
            self.events = []
        def publish(self, event):
            self.events.append(event)
        def flush(self):
            pass

    publisher = FakePublisher()
    run = ingest_records(setup_db, [{"job_id": "1", "title": "Data Engineer"}], "fixture", publisher)
    assert run.status == "published"
    assert len(publisher.events) == 1
    assert setup_db.query(JobListing).count() == 0

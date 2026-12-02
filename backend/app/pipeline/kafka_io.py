"""Kafka transport with manual offsets and a durable dead-letter topic."""
import json
import logging
from confluent_kafka import Consumer, Producer, KafkaException
from pydantic import ValidationError
from app.config import get_settings
from app.database import SessionLocal, init_db
from app.models.db_models import RejectedJob
from app.pipeline.contracts import JobEvent
from app.pipeline.storage import persist_event

logger = logging.getLogger(__name__)


class JobProducer:
    def __init__(self, bootstrap_servers: str, topic: str):
        self.topic = topic
        self.client = Producer({"bootstrap.servers": bootstrap_servers, "enable.idempotence": True, "acks": "all"})
        self.errors = []

    def publish(self, event: JobEvent):
        def delivered(error, message):
            if error:
                self.errors.append(str(error))
        self.client.produce(self.topic, key=event.job_id, value=event.model_dump_json(), callback=delivered)
        self.client.poll(0)

    def flush(self):
        remaining = self.client.flush(30)
        if remaining or self.errors:
            raise KafkaException(f"Kafka delivery failed: {remaining} pending, {len(self.errors)} errors")


def consume_forever(max_messages: int | None = None):
    settings = get_settings()
    init_db()
    consumer = Consumer({
        "bootstrap.servers": settings.KAFKA_BOOTSTRAP_SERVERS,
        "group.id": "findurwayv3-job-persistence-v1",
        "enable.auto.commit": False,
        "auto.offset.reset": "earliest",
    })
    dead_letter = JobProducer(settings.KAFKA_BOOTSTRAP_SERVERS, settings.KAFKA_DLQ_TOPIC)
    consumer.subscribe([settings.KAFKA_TOPIC])
    processed_count = 0
    try:
        while True:
            message = consumer.poll(1.0)
            if message is None:
                continue
            if message.error():
                logger.error("kafka_poll_error=%s", message.error())
                continue
            try:
                event = JobEvent.model_validate_json(message.value())
            except ValidationError as exc:
                payload = message.value().decode("utf-8", errors="replace")
                dead_letter.client.produce(
                    settings.KAFKA_DLQ_TOPIC, key=message.key(),
                    value=json.dumps({"payload": payload, "reason": str(exc)[:500]}),
                )
                dead_letter.flush()
                with SessionLocal.begin() as db:
                    db.add(RejectedJob(source="kafka", raw_payload={"payload": payload}, reason=str(exc)[:500]))
                consumer.commit(message=message, asynchronous=False)
                logger.warning("kafka_dead_letter partition=%s offset=%s", message.partition(), message.offset())
                processed_count += 1
                if max_messages is not None and processed_count >= max_messages:
                    break
                continue
            try:
                with SessionLocal.begin() as db:
                    inserted = persist_event(db, event)
                consumer.commit(message=message, asynchronous=False)
                logger.info("kafka_processed job_id=%s inserted=%s partition=%s offset=%s", event.job_id, inserted, message.partition(), message.offset())
                processed_count += 1
                if max_messages is not None and processed_count >= max_messages:
                    break
            except Exception:
                logger.exception("kafka_processing_failed partition=%s offset=%s", message.partition(), message.offset())
                # The offset is not committed; the same event is retried after recovery.
                raise
    finally:
        consumer.close()


if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-messages", type=int, default=None)
    args = parser.parse_args()
    consume_forever(args.max_messages)

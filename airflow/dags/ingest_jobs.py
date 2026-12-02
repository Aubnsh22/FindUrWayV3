"""Airflow orchestrates collection; Kafka optionally transports validated events."""
import asyncio
from datetime import datetime, timedelta, timezone
from airflow import DAG
from airflow.operators.python import PythonOperator


def run_collection():
    from app.pipeline.ingest import collect_and_ingest
    asyncio.run(collect_and_ingest())


with DAG(
    dag_id="findurwayv3_job_ingestion",
    description="Collect, validate and publish or persist jobs once daily",
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    schedule="@daily",
    catchup=False,
    default_args={"owner": "findurwayv3", "retries": 2, "retry_delay": timedelta(minutes=5)},
    tags=["findurwayv3", "ingestion"],
) as dag:
    PythonOperator(task_id="collect_and_ingest", python_callable=run_collection)

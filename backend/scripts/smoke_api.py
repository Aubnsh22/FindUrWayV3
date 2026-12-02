"""ASGI smoke check against the configured V3 database."""
import asyncio
import httpx
from app.main import app


async def main():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        ready = await client.get("/ready")
        ready.raise_for_status()
        market = await client.get("/api/market/insights")
        market.raise_for_status()
        jobs = await client.get("/api/jobs/search", params={"query": "data", "limit": 5})
        jobs.raise_for_status()
        analysis = await client.post("/api/analyze", json={"text": "I build data pipelines with Python SQL Spark Airflow and Kafka."})
        analysis.raise_for_status()
        print({"ready": ready.json()["status"], "stored_jobs": market.json()["total_jobs"],
               "metrics_origin": market.json()["metrics_origin"], "search_total": jobs.json()["total"],
               "matched_jobs": len(analysis.json()["jobs"]), "data_origin": market.json()["data_origin"]})


if __name__ == "__main__":
    asyncio.run(main())

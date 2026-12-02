"""Exercise prompt-specific search against configured V3 sources and database."""
import asyncio
import httpx
from app.main import app


async def main():
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=60) as client:
        response = await client.post("/api/analyze", json={
            "text": "I know Python, SQL, Spark and Airflow. I am seeking a data engineering internship in Tangier."
        })
        response.raise_for_status()
        result = response.json()
        jobs = result["jobs"]
        assert all("internship" in job["title"].lower() and "tangier" in job["location"].lower() for job in jobs)
        print({"intent": result["search_context"], "matched": len(jobs),
               "sources": sorted({job["source"] for job in jobs}),
               "scores": [job["match_percentage"] for job in jobs],
               "linkedin_search_link": bool(result["search_links"])})
        response = await client.post("/api/analyze", json={
            "text": "I build Python and Java services. I am seeking a software engineer job in Berlin.",
            "opportunity_type": "job",
        })
        response.raise_for_status()
        result = response.json()
        assert all("berlin" in job["location"].lower() and "intern" not in job["title"].lower() for job in result["jobs"])
        print({"intent": result["search_context"], "matched": len(result["jobs"]),
               "sources": sorted({job["source"] for job in result["jobs"]}),
               "top_jobs": [(job["title"], job["match_percentage"]) for job in result["jobs"][:5]]})


if __name__ == "__main__":
    asyncio.run(main())

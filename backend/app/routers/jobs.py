"""
Jobs Router — Browse, search, and filter job listings.
Provides trending skills and categories endpoints.
"""
from fastapi import APIRouter, Query, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.database import get_db
from app.models.db_models import JobListing
from app.services.market_service import get_market_metrics
from typing import List, Optional
from app.models.schemas import TrendingSkill, JobCategory
from app.services.job_source_manager import JobSourceManager
from app.services.source_registry import get_source_registry
import logging

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/jobs", tags=["Jobs"])


@router.get("/sources")
def source_registry(db: Session = Depends(get_db)):
    return {"sources": get_source_registry(db)}


@router.get("/search")
async def search_jobs(
    query: str = Query("data science", description="Search query"),
    location: str = Query("", description="Location filter"),
    category: str = Query("", description="Category filter"),
    page: int = Query(1, ge=1, description="Page number"),
    limit: int = Query(15, ge=1, le=50, description="Results per page"),
    include_demo: bool = Query(False, description="Include synthetic demonstration records"),
    db: Session = Depends(get_db),
):
    """Search for jobs with optional filters."""
    try:
        statement = db.query(JobListing)
        statement = statement.filter(JobListing.listing_status != "expired")
        if not include_demo:
            statement = statement.filter(JobListing.is_demo.is_(False))
        if query:
            term = f"%{query}%"
            statement = statement.filter(JobListing.title.ilike(term) | JobListing.description.ilike(term))
        if location:
            statement = statement.filter(JobListing.location.ilike(f"%{location}%"))
        if category:
            statement = statement.filter(JobListing.category == category)
        total = statement.count()
        rows = statement.order_by(JobListing.fetched_at.desc(), JobListing.id.desc()).offset((page - 1) * limit).limit(limit).all()
        jobs = [dict(job_id=j.job_id, title=j.title, company=j.company, location=j.location,
                     description=j.description, salary_min=j.salary_min, salary_max=j.salary_max,
                     category=j.category, url=j.url, source=j.source, is_demo=j.is_demo,
                     listing_status=j.listing_status, opportunity_type=j.opportunity_type) for j in rows]
        return {
            "jobs": jobs,
            "total": total,
            "page": page,
            "query": query,
        }
    except Exception:
        logger.exception("Job search failed")
        raise


@router.get("/trending", response_model=List[TrendingSkill])
def get_trending_skills(db: Session = Depends(get_db)):
    """
    Get currently trending skills based on job market analysis.
    Returns the most in-demand skills in Morocco's tech sector.
    """
    return get_market_metrics(db)[1]


@router.get("/categories", response_model=List[JobCategory])
def get_categories(db: Session = Depends(get_db)):
    """Get available job categories with listing counts."""
    return get_market_metrics(db)[2]

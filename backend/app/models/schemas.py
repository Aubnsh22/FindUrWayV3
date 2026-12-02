from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Literal
from datetime import datetime


# ─── Request Schemas ───────────────────────────────────────────

class ProfileInput(BaseModel):
    text: str = Field(
        ..., min_length=3, max_length=5000,
        description="User's profile description including skills, projects, experience"
    )
    preferred_city: str = Field(
        "", max_length=100,
        description="Preferred city for job search (e.g. Casablanca, Rabat, Marrakech)"
    )
    preferred_categories: List[str] = Field(
        [],
        description="Preferred job categories to prioritize (e.g. AI / Machine Learning, Data Science)"
    )
    min_match_score: float = Field(
        0.0, ge=0.0, le=100.0,
        description="Minimum match percentage threshold (0-100)"
    )
    opportunity_type: Literal["auto", "job", "internship"] = "auto"
    include_demo: bool = False


class SaveJobRequest(BaseModel):
    job_id: str
    title: str
    company: str = "Unknown"
    location: str = "Morocco"
    description: str = ""
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    category: str = ""
    url: str = ""
    match_percentage: float = 0.0
    matched_skills: List[str] = []
    missing_skills: List[str] = []


# ─── Response Schemas ──────────────────────────────────────────

class MatchExplanation(BaseModel):
    summary: str = ""
    matched_skills_detail: List[str] = []
    missing_skills_detail: List[str] = []
    compatibility: str = ""
    skill_tier_breakdown: Optional[dict] = None
    lexical_relevance: float = 0.0
    semantic_relevance: Optional[float] = None
    business_rule_contribution: float = 0.0


class JobResult(BaseModel):
    job_id: str
    source: str = ""
    opportunity_type: Literal["job", "internship"] = "job"
    title: str
    company: str
    location: str
    description: str
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    category: str = ""
    url: str = ""
    match_percentage: float = Field(..., ge=0, le=100)
    score_basis: Literal["cv_compatibility", "query_relevance"] = "cv_compatibility"
    matched_skills: List[str] = []
    missing_skills: List[str] = []
    explanation: Optional[MatchExplanation] = None
    created: Optional[str] = None
    is_demo: bool = False
    listing_status: Literal["unknown", "active", "stale", "expired", "demo"] = "unknown"
    source_references: list[dict[str, str]] = []


class BroaderSuggestion(BaseModel):
    job_id: str
    title: str
    company: str
    location: str
    source: str
    url: str
    listing_status: str = "unknown"
    reason: str


class SkillAnalysis(BaseModel):
    technical_skills: List[str] = []
    soft_skills: List[str] = []
    tools: List[str] = []
    languages: List[str] = []
    frameworks: List[str] = []


class CareerInsight(BaseModel):
    title: str
    description: str
    icon: str = "lightbulb"


class LearningPath(BaseModel):
    skill: str
    reason: str
    resources: List[str] = []
    priority: str = "medium"
    impact_score: Optional[float] = None
    impact_label: Optional[str] = None


class AnalysisResponse(BaseModel):
    jobs: List[JobResult]
    broader_suggestions: List[BroaderSuggestion] = []
    skills: SkillAnalysis
    career_insights: List[CareerInsight]
    learning_paths: List[LearningPath]
    top_categories: List[str]
    avg_match_score: float
    total_jobs_analyzed: int
    market_intel: Optional["MarketInsight"] = None
    search_context: dict = {}
    search_links: list[dict] = []


class SavedJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    job_id: str
    title: str
    company: str
    location: str
    description: str
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    category: str
    url: str
    match_percentage: float
    matched_skills: List[str]
    missing_skills: List[str]
    created_at: Optional[datetime] = None


class TrendingSkill(BaseModel):
    name: str
    count: int
    growth: float = 0.0
    category: str = ""


class JobCategory(BaseModel):
    name: str
    count: int
    tag: str = ""


class SectorTrend(BaseModel):
    sector: str
    growth_pct: float
    demand_level: str
    key_skills: List[str] = []


class HiringHotspot(BaseModel):
    city: str
    job_count: int
    avg_salary_mad: Optional[float] = None


class MarketInsight(BaseModel):
    trending_sectors: List[SectorTrend] = []
    most_demanded_skills: List[str] = []
    hiring_hotspots: List[HiringHotspot] = []
    salary_range_mad: Optional[str] = None
    market_summary: str = ""
    total_jobs: int = 0
    synthetic_count: int = 0
    active_count: int = 0
    stale_count: int = 0
    unknown_count: int = 0
    moroccan_count_approx: int = 0
    internship_count: int = 0
    pfe_title_count: int = 0
    coverage_method: str = "location string heuristic"
    data_origin: str = "stored"
    jobs_by_source: dict[str, int] = {}
    pipeline_status: dict = {}
    metrics_origin: str = "job_listings"

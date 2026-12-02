"""
SQLAlchemy ORM models for the FindUrWay database.
Stores saved jobs, user profiles, and analysis history.
"""
from sqlalchemy import Column, Integer, String, Float, Text, DateTime, JSON, Boolean, ForeignKey, UniqueConstraint, Index
from sqlalchemy.sql import func
from app.database import Base


class SavedJob(Base):
    """Model for jobs saved by users."""
    __tablename__ = "saved_jobs"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_saved_job_user"),)

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    job_id = Column(String(255), nullable=False)
    title = Column(String(500), nullable=False)
    company = Column(String(500), default="Unknown")
    location = Column(String(500), default="Morocco")
    description = Column(Text, default="")
    salary_min = Column(Float, nullable=True)
    salary_max = Column(Float, nullable=True)
    category = Column(String(255), default="")
    url = Column(String(1000), default="")
    match_percentage = Column(Float, default=0.0)
    matched_skills = Column(JSON, default=list)
    missing_skills = Column(JSON, default=list)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class AnalysisHistory(Base):
    """Model for storing analysis results in the data warehouse."""
    __tablename__ = "analysis_history"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    profile_name = Column(String(255), default="")
    profile_text = Column(Text, nullable=False)
    extracted_skills = Column(JSON, default=list)
    top_categories = Column(JSON, default=list)
    avg_match_score = Column(Float, default=0.0)
    jobs_matched = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class JobListing(Base):
    """Data warehouse table: stores fetched job listings for analytics."""
    __tablename__ = "job_listings"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    job_id = Column(String(255), unique=True, index=True)
    title = Column(String(500), nullable=False)
    company = Column(String(500), default="Unknown")
    location = Column(String(500), default="")
    description = Column(Text, default="")
    salary_min = Column(Float, nullable=True)
    salary_max = Column(Float, nullable=True)
    category = Column(String(255), default="")
    url = Column(String(1000), default="")
    source = Column(String(100), default="adzuna")
    skills = Column(JSON, default=list)
    published_at = Column(DateTime(timezone=True), nullable=True)
    is_demo = Column(Boolean, nullable=False, default=False)
    opportunity_type = Column(String(30), nullable=False, default="job")
    fetched_at = Column(DateTime(timezone=True), server_default=func.now())
    first_seen_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_seen_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_verified_at = Column(DateTime(timezone=True), nullable=True)
    listing_status = Column(String(30), nullable=False, default="unknown")
    missing_polls = Column(Integer, nullable=False, default=0)
    __table_args__ = (
        Index("ix_job_source_category", "source", "category"),
        Index("ix_job_source_freshness", "source", "listing_status", "last_seen_at"),
    )


class User(Base):
    """Model for registered users (login/signup)."""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    username = Column(String(100), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class SearchConversation(Base):
    """User-isolated search preferences; no CV body or prompt transcript stored."""
    __tablename__ = "search_conversations"

    id = Column(String(36), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    intent_state = Column(JSON, nullable=False, default=dict)
    last_job_ids = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)


class SkillDemand(Base):
    """Data warehouse table: tracks skill demand over time."""
    __tablename__ = "skill_demand"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    skill_name = Column(String(255), nullable=False, index=True)
    demand_count = Column(Integer, default=0)
    category = Column(String(255), default="")
    recorded_at = Column(DateTime(timezone=True), server_default=func.now())


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    id = Column(Integer, primary_key=True)
    source = Column(String(100), nullable=False, index=True)
    status = Column(String(30), nullable=False)
    processed_count = Column(Integer, nullable=False, default=0)
    inserted_count = Column(Integer, nullable=False, default=0)
    duplicate_count = Column(Integer, nullable=False, default=0)
    rejected_count = Column(Integer, nullable=False, default=0)
    error = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    finished_at = Column(DateTime(timezone=True), nullable=True)
    duration_ms = Column(Float, nullable=True)


class RejectedJob(Base):
    __tablename__ = "rejected_jobs"
    id = Column(Integer, primary_key=True)
    source = Column(String(100), nullable=False)
    raw_payload = Column(JSON, nullable=False)
    reason = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

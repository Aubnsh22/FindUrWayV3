"""Versioned job event contract and batch quality checks."""
from datetime import datetime, timezone
from typing import Any
from typing import Literal
import re
import pandas as pd
import pandera.pandas as pa
from pandera import Check, Column
from pydantic import BaseModel, Field, field_validator, model_validator
from app.services.skill_service import extract_skills


class JobEvent(BaseModel):
    schema_version: int = Field(default=1, ge=1, le=1)
    job_id: str = Field(min_length=3, max_length=255)
    source: str = Field(min_length=2, max_length=100)
    source_job_id: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=2, max_length=500)
    company: str = Field(default="Unknown", max_length=500)
    location: str = Field(default="", max_length=500)
    description: str = ""
    skills: list[str] = Field(default_factory=list)
    category: str = ""
    url: str = ""
    salary_min: float | None = None
    salary_max: float | None = None
    published_at: datetime | None = None
    ingested_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    is_demo: bool = False
    opportunity_type: Literal["job", "internship"] = "job"

    @field_validator("skills")
    @classmethod
    def normalized_skills(cls, value: list[str]) -> list[str]:
        return sorted({skill.strip().lower() for skill in value if isinstance(skill, str) and skill.strip()})

    @model_validator(mode="after")
    def check_salary(self):
        if self.salary_min is not None and self.salary_min < 0:
            raise ValueError("salary_min must be nonnegative")
        if self.salary_max is not None and self.salary_max < 0:
            raise ValueError("salary_max must be nonnegative")
        if self.salary_min is not None and self.salary_max is not None and self.salary_min > self.salary_max:
            raise ValueError("salary_min exceeds salary_max")
        if self.job_id != f"{self.source}:{self.source_job_id}":
            raise ValueError("job_id must be namespaced by source")
        return self


JOB_FRAME_SCHEMA = pa.DataFrameSchema({
    "job_id": Column(str, unique=True, nullable=False),
    "source": Column(str, Check.str_matches(r"^(adzuna|france_travail|arbeitnow|fixture|(greenhouse|lever|ashby|smartrecruiters)_[a-z0-9][a-z0-9_-]{1,79})$"), nullable=False),
    "title": Column(str, Check.str_length(min_value=2), nullable=False),
    "company": Column(str, nullable=False),
    "opportunity_type": Column(str, Check.isin(["job", "internship"]), nullable=False),
    "salary_min": Column(float, Check.ge(0), nullable=True, coerce=True),
    "salary_max": Column(float, Check.ge(0), nullable=True, coerce=True),
}, strict=False)


def normalize_job(raw: dict[str, Any], source: str) -> tuple[JobEvent, bool]:
    """Normalize a provider record; return whether a safe repair was required."""
    raw_id = str(raw.get("job_id") or "").strip()
    if not raw_id:
        raise ValueError("missing source job identifier")
    prefix = f"{source}:"
    source_id = raw_id[len(prefix):] if raw_id.startswith(prefix) else raw_id
    title = str(raw.get("title") or "").strip()
    if not title:
        raise ValueError("missing title")
    repaired = title != raw.get("title") or not raw.get("company") or not raw_id.startswith(prefix)
    published = raw.get("created") or raw.get("published_at")
    if isinstance(published, str):
        published = datetime.fromisoformat(published.replace("Z", "+00:00")) if published else None
    skills = raw.get("skills") or []
    if isinstance(skills, str):
        skills = [item.strip() for item in skills.split(",")]
        repaired = True
    if not skills:
        analysis = extract_skills(f"{title} {raw.get('description') or ''}")
        skills = analysis.technical_skills + analysis.frameworks + analysis.tools
    opportunity_type = raw.get("opportunity_type") or (
        "internship" if re.search(r"\b(intern(ship)?|trainee|praktik\w*|stage|stagiaire|werkstudent)\b", title, re.I) else "job"
    )
    event = JobEvent(
        job_id=f"{source}:{source_id}", source=source, source_job_id=source_id,
        title=title, company=raw.get("company") or "Unknown",
        location=raw.get("location") or "", description=raw.get("description") or "",
        skills=skills, category=raw.get("category") or "", url=raw.get("url") or "",
        salary_min=raw.get("salary_min"), salary_max=raw.get("salary_max"),
        published_at=published, is_demo=bool(raw.get("is_demo", False)),
        opportunity_type=opportunity_type,
    )
    return event, repaired


def validate_batch(records: list[dict[str, Any]], source: str):
    """Keep valid, repaired and rejected rows visible to the caller."""
    valid: list[JobEvent] = []
    repaired: list[JobEvent] = []
    rejected: list[tuple[dict, str]] = []
    seen: set[str] = set()
    for raw in records:
        try:
            event, changed = normalize_job(raw, source)
            if event.job_id in seen:
                rejected.append((raw, "duplicate in batch"))
                continue
            JOB_FRAME_SCHEMA.validate(pd.DataFrame([{
                "job_id": event.job_id, "source": event.source, "title": event.title,
                "company": event.company, "salary_min": event.salary_min,
                "salary_max": event.salary_max,
                "opportunity_type": event.opportunity_type,
            }]))
            seen.add(event.job_id)
            (repaired if changed else valid).append(event)
        except Exception as exc:
            rejected.append((raw, str(exc)[:500]))
    return valid, repaired, rejected

from fastapi import APIRouter, HTTPException, Depends, UploadFile, File, Form
from sqlalchemy.orm import Session
from app.models.schemas import (
    ProfileInput, AnalysisResponse, JobResult,
    SkillAnalysis, CareerInsight, LearningPath, MarketInsight,
    SectorTrend, HiringHotspot,
)
from app.models.db_models import AnalysisHistory, JobListing, User
from app.services.job_source_manager import JobSourceManager, SEARCH_QUERIES
from app.services.search_intent import CITY_ALIASES, fold, parse_search_intent, matches_constraints
from app.services.search_quality import ROLE_TERMS, broader_suggestions, city_priority, deduplicate_jobs, query_relevance_score, role_matches
from app.services.matching_service import match_profile_to_jobs
from app.services.market_service import get_market_metrics
from app.services.skill_service import (
    extract_skills, determine_top_categories,
    generate_career_insights, generate_learning_paths,
)
from app.routers.auth import get_optional_user
from app.database import get_db
from sqlalchemy import or_
import logging
import tempfile
import os

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Analysis"])
QUERY_ROLES = {
    "data engineer": "dataengineering", "data scientist": "datascience",
    "data analyst": "datascience", "machine learning engineer": "aiml",
    "frontend developer": "frontend", "backend developer": "software",
    "software engineer": "software", "full stack developer": "fullstack",
    "devops engineer": "devops", "business intelligence analyst": "datascience",
}


@router.post("/analyze", response_model=AnalysisResponse)
async def analyze_profile(
    profile: ProfileInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_optional_user),
):
    try:
        skills = extract_skills(profile.text)
        query_only = not (skills.technical_skills or skills.frameworks or skills.tools)
        logger.info(f"Extracted {len(skills.technical_skills)} technical skills")

        top_categories = determine_top_categories(skills)
        if not top_categories:
            top_categories = ["Data Science", "Software Engineering"]

        intent = parse_search_intent(
            profile.text, profile.preferred_city, profile.opportunity_type,
            fallback_role=SEARCH_QUERIES.get(top_categories[0], "software engineer"),
        )
        requested_role = parse_search_intent(
            profile.text, profile.preferred_city, profile.opportunity_type,
            fallback_role="",
        ).query

        # Search local real records first. Apply reliable filters in SQL before the
        # bounded candidate set; final hard constraints are checked again below.
        statement = db.query(JobListing)
        statement = statement.filter(JobListing.listing_status != "expired")
        if not profile.include_demo:
            statement = statement.filter(JobListing.is_demo.is_(False))
        if intent.opportunity_type in {"job", "internship"}:
            statement = statement.filter(JobListing.opportunity_type == intent.opportunity_type)
        if len(intent.cities) == 1:
            aliases = CITY_ALIASES.get(fold(intent.cities[0]), (intent.cities[0],))
            statement = statement.filter(or_(*(JobListing.location.ilike(f"%{alias}%") for alias in aliases)))
        if intent.query:
            terms = ROLE_TERMS.get(intent.query, (intent.query,))
            role_predicates = [column.ilike(f"%{term}%") for term in terms if len(term) > 2
                               for column in (JobListing.title, JobListing.description)]
            if requested_role and role_predicates:
                statement = statement.filter(or_(*role_predicates))
            elif role_predicates:
                statement = statement.filter(or_(*role_predicates, JobListing.category.in_(top_categories)))
        db_jobs = statement.order_by(JobListing.fetched_at.desc()).limit(500).all()
        raw_db_jobs = []
        for j in db_jobs:
            raw_db_jobs.append({
                "job_id": j.job_id,
                "source": j.source,
                "title": j.title,
                "company": j.company,
                "location": j.location,
                "description": j.description,
                "salary_min": j.salary_min,
                "salary_max": j.salary_max,
                "category": j.category,
                "url": j.url,
                "is_demo": j.is_demo,
                "opportunity_type": j.opportunity_type,
                "listing_status": j.listing_status,
            })
        local_matching = [job for job in raw_db_jobs if matches_constraints(job, intent)]
        raw_jobs = []
        external_searched = len(local_matching) < (5 if intent.pfe_only else 10)
        if external_searched:
            manager = JobSourceManager()
            try:
                raw_jobs = await manager.fetch_all(
                    query=intent.query, location="",
                    opportunity_type=intent.opportunity_type, results_per_page=50,
                )
            except Exception as exc:
                logger.warning("federated_search_failed error_type=%s", type(exc).__name__)
            # Store only real, validated results through the existing ingestion
            # contract. Replays are idempotent and quality failures are recorded.
            from app.pipeline.ingest import ingest_records
            for source_name in {job.get("source", "") for job in raw_jobs if not job.get("is_demo")}:
                if source_name:
                    ingest_records(db, [job for job in raw_jobs if job.get("source") == source_name and not job.get("is_demo")], source_name)
        if not profile.include_demo:
            raw_jobs = [job for job in raw_jobs if not job.get("is_demo")]
        logger.info("search_candidates local=%d external=%d external_searched=%s", len(raw_db_jobs), len(raw_jobs), external_searched)

        merged_jobs = deduplicate_jobs(raw_db_jobs + raw_jobs)
        merged_jobs = [job for job in merged_jobs if matches_constraints(job, intent)
                       and (not requested_role or role_matches(job, requested_role))]

        matched_jobs = match_profile_to_jobs(
            profile.text, merged_jobs,
            preferred_city=profile.preferred_city,
            min_match_score=0.0 if query_only else profile.min_match_score,
            preferred_categories=profile.preferred_categories,
            target_role=QUERY_ROLES.get(intent.query, ""),
        )
        if query_only:
            for job in matched_jobs:
                job.match_percentage = query_relevance_score({
                    "title": job.title, "description": job.description, "location": job.location,
                    "listing_status": job.listing_status,
                }, intent)
                job.score_basis = "query_relevance"
                job.missing_skills = []
                if job.explanation:
                    job.explanation.summary = (
                        "The source listing satisfies the requested search filters. "
                        "This is search relevance; CV compatibility was not evaluated."
                    )
                    job.explanation.compatibility = "Upload a CV or include demonstrated skills for personalized matching."
                    job.explanation.missing_skills_detail = []
            matched_jobs = [job for job in matched_jobs if job.match_percentage >= profile.min_match_score]
        matched_jobs.sort(key=lambda job: (city_priority({"location": job.location}, intent),
                                           -job.match_percentage))
        suggestions = []
        if len(matched_jobs) < 5:
            nearby = db.query(JobListing).filter(JobListing.is_demo.is_(False),
                                                 JobListing.listing_status != "expired").limit(1500).all()
            suggestion_rows = [dict(
                job_id=j.job_id, title=j.title, company=j.company, location=j.location,
                description=j.description, source=j.source, url=j.url,
                opportunity_type=j.opportunity_type, listing_status=j.listing_status,
                salary_min=j.salary_min, salary_max=j.salary_max, is_demo=j.is_demo,
            ) for j in nearby]
            suggestions = broader_suggestions(suggestion_rows + raw_jobs, intent,
                                               {job.job_id for job in matched_jobs})

        avg_match = (
            sum(j.match_percentage for j in matched_jobs) / len(matched_jobs)
            if matched_jobs else 0
        )

        career_insights = generate_career_insights(skills, top_categories, avg_match)
        learning_paths = generate_learning_paths(skills, top_categories)
        market_intel = get_market_metrics(db)[0]

        try:
            history = AnalysisHistory(
                user_id=current_user.id if current_user else None,
                profile_text=profile.text[:1000],
                extracted_skills=[
                    s for s in skills.technical_skills + skills.frameworks
                ],
                top_categories=top_categories,
                avg_match_score=round(avg_match, 2),
                jobs_matched=len(matched_jobs),
            )
            db.add(history)
            db.commit()
        except Exception as e:
            logger.error(f"Failed to store analysis history: {e}")
            db.rollback()

        return AnalysisResponse(
            jobs=matched_jobs[:20],
            broader_suggestions=suggestions,
            skills=skills,
            career_insights=career_insights,
            learning_paths=learning_paths,
            top_categories=top_categories,
            avg_match_score=round(avg_match, 1),
            total_jobs_analyzed=len(merged_jobs),
            market_intel=market_intel,
            search_context={"query": intent.query, "cities": intent.cities,
                            "opportunity_type": intent.opportunity_type,
                            "remote_only": intent.remote_only,
                            "pfe_only": intent.pfe_only,
                            "paid_only": intent.paid_only,
                            "exclude_unpaid": intent.exclude_unpaid,
                            "exclude_senior": intent.exclude_senior,
                            "external_searched": external_searched,
                            "external_candidates": len(raw_jobs),
                            "exact_count": len(matched_jobs),
                            "broader_count": len(suggestions),
                            "score_basis": "query_relevance" if query_only else "cv_compatibility",
                            "include_demo": profile.include_demo},
            search_links=[
                {"source": "LinkedIn", "url": intent.linkedin_url(), "label": "Search LinkedIn directly (external results)"},
                {"source": "Indeed", "url": intent.indeed_url(), "label": "Search Indeed directly (external results)"},
            ],
        )

    except Exception:
        logger.exception("Analysis failed")
        raise HTTPException(status_code=500, detail="Analysis temporarily unavailable")


@router.get("/market/insights", response_model=MarketInsight)
def get_market_insights(db: Session = Depends(get_db)):
    return get_market_metrics(db)[0]


@router.post("/analyze/cv", response_model=AnalysisResponse)
async def analyze_cv(
    file: UploadFile = File(...),
    preferred_city: str = Form(""),
    opportunity_type: str = Form("auto"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_optional_user),
):
    """
    Upload a CV/resume file and automatically extract skills + match to jobs.
    Supported formats: PDF, DOCX, TXT, PNG, JPG
    """
    try:
        text = await _extract_text_from_file(file)
        if not text or len(text.strip()) < 20:
            raise HTTPException(status_code=400, detail="Could not extract enough text from CV")

        profile = ProfileInput(text=text, preferred_city=preferred_city, opportunity_type=opportunity_type)
        return await analyze_profile(profile, db, current_user)

    except HTTPException:
        raise
    except Exception:
        logger.exception("CV analysis failed")
        raise HTTPException(status_code=500, detail="CV analysis temporarily unavailable")


async def _extract_text_from_file(file: UploadFile) -> str:
    ext = os.path.splitext(file.filename or "")[1].lower()
    content = await file.read(5_000_001)
    if len(content) > 5_000_000:
        raise HTTPException(status_code=413, detail="CV exceeds 5 MB limit")

    if ext == ".txt":
        return content.decode("utf-8", errors="ignore")

    if ext == ".docx":
        from docx import Document
        import io
        return "\n".join(p.text for p in Document(io.BytesIO(content)).paragraphs)

    if ext in (".png", ".jpg", ".jpeg"):
        try:
            import pytesseract
            from PIL import Image
            import io
            img = Image.open(io.BytesIO(content))
            return pytesseract.image_to_string(img)
        except ImportError:
            logger.warning("pytesseract not installed, trying paddleocr fallback")
            raise HTTPException(status_code=415, detail="Image OCR is unavailable")

    if ext == ".pdf":
        try:
            import PyPDF2
            import io
            reader = PyPDF2.PdfReader(io.BytesIO(content))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
            if text.strip():
                return text
        except ImportError:
            logger.warning("PyPDF2 not installed")

        try:
            return _ocr_with_paddle_pdf(content)
        except Exception as e:
            logger.warning(f"PDF OCR failed: {e}")

    raise HTTPException(
        status_code=400,
        detail=f"Unsupported file format: {ext}. Supported: .txt, .pdf, .png, .jpg, .jpeg"
    )


def _ocr_with_paddle(file: UploadFile) -> str:
    try:
        from paddleocr import PaddleOCR
        ocr = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
            tmp.write(file.file.read())
            tmp_path = tmp.name
        result = ocr.ocr(tmp_path, cls=True)
        os.unlink(tmp_path)
        texts = []
        for line_group in result:
            for line in line_group:
                texts.append(line[1][0])
        return " ".join(texts)
    except Exception as e:
        logger.error(f"PaddleOCR failed: {e}")
        return ""


def _ocr_with_paddle_pdf(content: bytes) -> str:
    try:
        import fitz
        import io
        doc = fitz.open(stream=io.BytesIO(content), filetype="pdf")
        text = ""
        for page in doc:
            text += page.get_text()
        if text.strip():
            return text
        from paddleocr import PaddleOCR
        ocr = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
        texts = []
        for page_num in range(len(doc)):
            page = doc[page_num]
            pix = page.get_pixmap()
            img_bytes = pix.tobytes("png")
            import tempfile
            with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
                tmp.write(img_bytes)
                tmp_path = tmp.name
            result = ocr.ocr(tmp_path, cls=True)
            os.unlink(tmp_path)
            for line_group in result:
                for line in line_group:
                    texts.append(line[1][0])
        return " ".join(texts)
    except Exception as e:
        logger.error(f"PaddleOCR PDF failed: {e}")
        return ""

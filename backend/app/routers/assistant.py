"""Authenticated conversational job search with user-isolated preference memory."""
from datetime import datetime, timedelta, timezone
import logging
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.schemas import BroaderSuggestion
from app.models.db_models import AnalysisHistory, SearchConversation, User
from app.routers.auth import get_current_user
from app.services.assistant_graph import run_search_graph
from app.services.assistant_intent import SearchFilters

router = APIRouter(prefix="/api/assistant", tags=["Assistant"])
logger = logging.getLogger(__name__)


class AssistantSearchRequest(BaseModel):
    message: str = Field(min_length=3, max_length=1000)
    conversation_id: UUID | None = None
    use_latest_profile: bool = False
    allow_external: bool = True


class AssistantJob(BaseModel):
    job_id: str
    title: str
    company: str
    location: str
    description: str = ""
    source: str
    url: str
    opportunity_type: str
    listing_status: str = "unknown"
    published_at: str | None = None
    relevance_score: float = Field(ge=0, le=100)
    matching_skills: list[str] = []
    skills_not_seen_in_profile: list[str] = []
    source_references: list[dict[str, str]] = []
    explanation: str


class AssistantSearchResponse(BaseModel):
    conversation_id: UUID
    filters: SearchFilters
    jobs: list[AssistantJob]
    broader_suggestions: list[BroaderSuggestion] = []
    search_links: list[dict[str, str]] = []
    assistant_message: str
    external_searched: bool
    external_error: bool
    model_used: bool
    trace: list[dict]


@router.post("/search", response_model=AssistantSearchResponse)
async def assistant_search(
    request: AssistantSearchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    db.query(SearchConversation).filter(
        SearchConversation.user_id == current_user.id, SearchConversation.expires_at < now
    ).delete(synchronize_session=False)
    if request.conversation_id:
        conversation = db.query(SearchConversation).filter(
            SearchConversation.id == str(request.conversation_id),
            SearchConversation.user_id == current_user.id,
            SearchConversation.expires_at >= now,
        ).first()
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        previous = conversation.intent_state
    else:
        conversation = SearchConversation(
            id=str(uuid4()), user_id=current_user.id, intent_state={},
            last_job_ids=[], expires_at=now + timedelta(days=30),
        )
        db.add(conversation)
        previous = {}
    profile_skills: list[str] = []
    if request.use_latest_profile:
        history = db.query(AnalysisHistory).filter(
            AnalysisHistory.user_id == current_user.id
        ).order_by(AnalysisHistory.id.desc()).first()
        profile_skills = list(history.extracted_skills or []) if history else []
    try:
        state = await run_search_graph(
            db, message=request.message, previous_filters=previous,
            profile_skills=profile_skills, allow_external=request.allow_external,
        )
        filters = SearchFilters.model_validate(state["filters"])
        jobs = [AssistantJob.model_validate(job) for job in state["jobs"]]
        suggestions = [BroaderSuggestion.model_validate(job) for job in state.get("suggestions", [])]
        conversation.intent_state = filters.model_dump()
        conversation.last_job_ids = [job.job_id for job in jobs]
        conversation.expires_at = now + timedelta(days=30)
        db.commit()
    except TimeoutError:
        db.rollback()
        raise HTTPException(status_code=504, detail="Search timed out; try a narrower query")
    except Exception as exc:
        db.rollback()
        logger.error("assistant_search_failed error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Search temporarily unavailable")
    if jobs:
        message = f"Found {len(jobs)} source listings matching the current filters. Scores describe search relevance, not hiring probability."
        if suggestions:
            message += f" Also showing {len(suggestions)} separately labeled nearby opportunities."
    else:
        message = "No verified exact listing meets all current filters in the covered sources."
        if suggestions:
            message += f" Showing {len(suggestions)} clearly labeled nearby suggestions."
        else:
            message += " Try a broader preference or use the direct source search links."
    if state.get("external_error"):
        message += " Some external feeds were unavailable; stored results are still shown."
    return AssistantSearchResponse(
        conversation_id=UUID(conversation.id), filters=filters, jobs=jobs,
        broader_suggestions=suggestions,
        search_links=[
            {"source": "LinkedIn", "url": filters.as_intent().linkedin_url()},
            {"source": "Indeed", "url": filters.as_intent().indeed_url()},
        ],
        assistant_message=message, external_searched=state.get("external_searched", False),
        external_error=state.get("external_error", False),
        model_used=state.get("model_used", False), trace=state.get("trace", []),
    )


@router.delete("/conversations/{conversation_id}", status_code=204)
def reset_conversation(
    conversation_id: UUID, current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    removed = db.query(SearchConversation).filter(
        SearchConversation.id == str(conversation_id), SearchConversation.user_id == current_user.id,
    ).delete(synchronize_session=False)
    if not removed:
        raise HTTPException(status_code=404, detail="Conversation not found")
    db.commit()

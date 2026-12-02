"""FindUrWayV3 FastAPI application."""
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from app.config import get_settings
from app.database import engine, init_db
from app.services import nlp_service
from app.routers import analysis, assistant, auth, jobs, saved_jobs

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        init_db()
        logger.info("FindUrWayV3 database schema initialized")
    except Exception:
        logger.exception("Database initialization failed")
    if settings.NLP_ENABLED:
        nlp_service.load_model(settings.MODEL_NAME)
    yield
    engine.dispose()


app = FastAPI(
    title="FindUrWayV3 API",
    description="Career job search, validated ingestion analytics and role-aware matching",
    version="3.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL, "http://localhost:5174", "http://127.0.0.1:5174"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
for router in (auth.router, analysis.router, assistant.router, jobs.router, saved_jobs.router):
    app.include_router(router)


@app.get("/", tags=["Health"])
def root():
    return {"name": "FindUrWayV3 API", "version": "3.0.0", "status": "running", "docs": "/docs"}


@app.get("/health", tags=["Health"])
def health_check():
    return {"status": "alive", "nlp_model": "loaded" if nlp_service.get_model() is not None else "keyword_fallback"}


@app.get("/ready", tags=["Health"])
def readiness_check():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Database readiness check failed")
        raise HTTPException(status_code=503, detail="Database unavailable")
    return {"status": "ready", "database": "connected"}

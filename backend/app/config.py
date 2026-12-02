"""
Application configuration using Pydantic Settings.
Reads from .env file and environment variables.
"""
import secrets
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Database
    DATABASE_URL: str = "sqlite:///./findurwayv3.db"

    # Adzuna API
    ADZUNA_APP_ID: str = ""
    ADZUNA_APP_KEY: str = ""

    # France Travail API
    FRANCE_TRAVAIL_CLIENT_ID: str = ""
    FRANCE_TRAVAIL_CLIENT_SECRET: str = ""

    # NLP Model
    MODEL_NAME: str = "all-MiniLM-L6-v2"
    NLP_ENABLED: bool = False
    OLLAMA_ENABLED: bool = False
    OLLAMA_MODEL: str = "qwen3:4b"
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"

    # CORS
    FRONTEND_URL: str = "http://localhost:5174"

    # JWT
    JWT_SECRET: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRY_MINUTES: int = 1440  # 24 hours

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    DEMO_MODE: bool = False
    ARBEITNOW_ENABLED: bool = False
    # Semicolon-separated provider:board:company entries for public employer boards.
    # Example: greenhouse:example:Example Corp;lever:another:Another Corp
    ATS_BOARDS: str = "ashby:TaptapSend:Taptap Send;ashby:harmattan-ai:Harmattan AI;lever:theodo:Theodo;lever:rws:RWS"
    SMARTRECRUITERS_COMPANIES: str = "Inetum2:Inetum;ALTEN:ALTEN;DigitalVirgo:Digital Virgo;Scalian:Scalian;Coface:Coface;trigo:TRIGO"
    INGESTION_TRANSPORT: str = "direct"
    KAFKA_BOOTSTRAP_SERVERS: str = "localhost:19092"
    KAFKA_TOPIC: str = "findurwayv3.jobs.normalized.v1"
    KAFKA_DLQ_TOPIC: str = "findurwayv3.jobs.deadletter.v1"


@lru_cache()
def get_settings() -> Settings:
    """Cached settings instance — only reads .env once."""
    return Settings()

"""
Application configuration loaded from environment variables.

Uses pydantic-settings to provide type-safe, validated configuration
with automatic .env file loading.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── 1. Application & Core ─────────────────────────────────────
    APP_NAME: str = "System Journal Miner - Hyperdatalab"
    ORGANIZATION: str = "Hyperdatalab"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    API_PORT: int = 8000

    # ── 2. API Prefix ─────────────────────────────────────────────
    API_V1_PREFIX: str = "/api/v1"

    # ── 3. Database (PostgreSQL) ──────────────────────────────────
    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@localhost:5432/jsm_db"
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "postgres"
    POSTGRES_DB: str = "jsm_db"
    POSTGRES_PORT: int = 5432

    # ── 4. Security & JWT & SSO ───────────────────────────────────
    SECRET_KEY: str = "dev-secret-key-do-not-use-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    SSO_ISSUER_URL: str = "https://auth-api.hyperdatalab.org"

    # ── 5. CORS ───────────────────────────────────────────────────
    CORS_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
    ]

    # ── 6. OpenAlex Academic API ──────────────────────────────────
    OPENALEX_BASE_URL: str = "https://api.openalex.org"
    OPENALEX_EMAIL: str = "admin@hyperdatalab.vn"
    OPENALEX_API_KEY: str | None = None
    OPENALEX_TIMEOUT: float = 15.0

    # ── 7. Message Queue & Cache (Redis 7) ────────────────────────
    REDIS_URL: str = "redis://localhost:6380/0"
    REDIS_PORT: int = 6380

    # ── 8. Canonical Object Storage (Cloudinary) ──────────────────
    CLOUDINARY_CLOUD_NAME: str | None = None
    CLOUDINARY_API_KEY: str | None = None
    CLOUDINARY_API_SECRET: str | None = None
    CLOUDINARY_FOLDER: str = "jsm-articles"
    CLOUDINARY_SECURE: bool = True

    STORAGE_PREFIX: str = "raw"
    AUTO_CLEANUP_RAW_FILES: bool = False

    @property
    def minio_prefix(self) -> str:
        """Backward compatibility property returning STORAGE_PREFIX."""
        return self.STORAGE_PREFIX

    @property
    def is_cloudinary_configured(self) -> bool:
        return bool(
            self.CLOUDINARY_CLOUD_NAME and self.CLOUDINARY_API_KEY and self.CLOUDINARY_API_SECRET
        )

    # ── 9. PDF Extraction (PyMuPDF4LLM Microservice) ──────────────
    PDF_PARSER_URL: str = "http://localhost:8075"
    PDF_PARSER_TIMEOUT: float = 60.0
    DOCKER_PDF_PARSER_URL: str = "http://pdf-parser:8000"

    # ── 10. Pipeline Execution & Network Tuning ───────────────────
    HTTP_DOWNLOAD_TIMEOUT: float = 30.0
    RQ_JOB_TIMEOUT: str = "2h"
    PIPELINE_CHUNK_SIZE: int = 30
    PIPELINE_CONCURRENCY: int = 5

    # ── 11. Database Management UI (pgAdmin 4) ────────────────────
    PGADMIN_PORT: int = 5050
    PGADMIN_DEFAULT_EMAIL: str = "admin@jsm.dev"
    PGADMIN_DEFAULT_PASSWORD: str = "admin"

    # ── 12. Docker Internal Network URLs ──────────────────────────
    DOCKER_DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@db:5432/jsm_db"
    DOCKER_REDIS_URL: str = "redis://redis:6379/0"

    # ── 13. Firebase Firestore Database ───────────────────────────
    FIREBASE_PROJECT_ID: str = "food-tour-b997a"
    FIREBASE_CREDENTIALS_PATH: str = "firebase-credentials.json"

    @property
    def is_development(self) -> bool:
        return self.ENVIRONMENT == "development"

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"


# Singleton instance
settings = Settings()

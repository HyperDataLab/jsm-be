"""
Application configuration loaded from environment variables.

Uses pydantic-settings to provide type-safe, validated configuration
with automatic .env file loading.
"""

import os
from pathlib import Path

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
    LOCAL_MODE: bool = False
    LOCAL_DATA_DIR: str | None = None
    LOCAL_SESSION_DAYS: int = 7

    # ── 2. API Prefix ─────────────────────────────────────────────
    API_V1_PREFIX: str = "/api/v1"
    DATABASE_URL: str = "sqlite:///./dev.db"

    # ── 4. Security & JWT & SSO ───────────────────────────────────
    SECRET_KEY: str = "dev-secret-key-do-not-use-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    SSO_ISSUER_URL: str = "https://rpr-grobid-gateway.hpl-storage.workers.dev"
    SSO_CACHE_TTL_SECONDS: int = 600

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

    @property
    def local_data_dir(self) -> Path:
        if self.LOCAL_DATA_DIR:
            root = Path(self.LOCAL_DATA_DIR).expanduser()
        else:
            base = (
                os.environ.get("LOCALAPPDATA")
                or os.environ.get("XDG_DATA_HOME")
                or (Path.home() / ".local" / "share")
            )
            root = Path(base) / "HyperDataLab" / "JSM"
        root.mkdir(parents=True, exist_ok=True)
        return root

    # ── 9. PDF Extraction (PyMuPDF4LLM Microservice & GROBID) ──────
    PDF_PARSER_URL: str = "http://localhost:8075"
    PDF_PARSER_TIMEOUT: float = 60.0
    DOCKER_PDF_PARSER_URL: str = "http://pdf-parser:8000"
    GROBID_URL: str = "http://localhost:8070"
    GROBID_PORT: int = 8070
    GROBID_JAVA_OPTS: str = "-Xmx2g -Xms512m"
    GROBID_TIMEOUT: float = 120.0

    # ── 10. Pipeline Execution & Network Tuning ───────────────────
    HTTP_DOWNLOAD_TIMEOUT: float = 30.0
    RQ_JOB_TIMEOUT: str = "2h"
    PIPELINE_CHUNK_SIZE: int = 30
    PIPELINE_CONCURRENCY: int = 5

    # ── 12. Docker Internal Network URLs ──────────────────────────
    DOCKER_REDIS_URL: str = "redis://redis:6379/0"

    # ── 13. Firebase Firestore Database ───────────────────────────
    FIREBASE_PROJECT_ID: str = "hyperdatalab-27172"
    FIREBASE_CREDENTIALS_PATH: str = "firebase-credentials.json"
    FIREBASE_CREDENTIALS_JSON: str | None = None

    @property
    def is_development(self) -> bool:
        return self.ENVIRONMENT == "development"

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"


# Singleton instance
settings = Settings()

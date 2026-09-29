"""
Application configuration loaded from environment variables.

Uses pydantic-settings to provide type-safe, validated configuration
with automatic .env file loading.
"""

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.paths import (
    get_app_data_dir,
    get_logs_dir,
    get_sqlite_path,
    get_storage_dir,
    sqlite_url,
)
from app.core.runtime_profile import RuntimeProfile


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

    # Runtime profile and user-writable desktop data location.
    RUNTIME_PROFILE: RuntimeProfile = RuntimeProfile.SERVER
    APP_DATA_DIR: Path | None = None

    # ── 2. API Prefix ─────────────────────────────────────────────
    API_V1_PREFIX: str = "/api/v1"

    # ── 3. Database (PostgreSQL) ──────────────────────────────────
    DATABASE_URL: str = "postgresql+psycopg://postgres:postgres@localhost:5432/jsm_db"
    SQLITE_PATH: Path | None = None
    SQLITE_BUSY_TIMEOUT_MS: int = 30_000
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
    LOCAL_RUNTIME_TOKEN: str | None = None
    RUNTIME_TOKEN_HEADER: str = "X-JSM-Runtime-Token"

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

    # ── 8. Ephemeral / Canonical Object Storage (MinIO) ───────────
    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadminpassword"
    MINIO_BUCKET_NAME: str = "jsm-articles"
    MINIO_PREFIX: str = "raw"
    MINIO_SECURE: bool = False
    MINIO_PORT: int = 9000
    MINIO_CONSOLE_PORT: int = 9001
    MINIO_BROWSER: str = "off"
    AUTO_CLEANUP_RAW_FILES: bool = False

    # ── 8b. Desktop local object-storage roots ────────────────────
    # Leave these unset to use the per-user default selected by the local adapter.
    STORAGE_ROOT: str | None = None
    STORAGE_STAGING_DIR: str | None = None
    STORAGE_ARTIFACTS_DIR: str | None = None

    @property
    def minio_prefix(self) -> str:
        return self.MINIO_PREFIX

    # ── 9. PDF to TEI-XML Extraction (GROBID) ─────────────────────
    GROBID_URL: str = "http://localhost:8070"
    GROBID_PORT: int = 8070
    GROBID_JAVA_OPTS: str = "-Xmx2g -Xms512m"
    GROBID_TIMEOUT: float = 120.0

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
    DOCKER_MINIO_ENDPOINT: str = "minio:9000"
    DOCKER_GROBID_URL: str = "http://grobid:8070"

    @field_validator("RUNTIME_PROFILE", mode="before")
    @classmethod
    def validate_runtime_profile(cls, value: str | RuntimeProfile) -> RuntimeProfile:
        return RuntimeProfile.parse(value)

    @field_validator("DEBUG", mode="before")
    @classmethod
    def validate_debug_flag(cls, value: bool | str) -> bool | str:
        # Some launch environments expose a build label (for example
        # DEBUG=release) instead of a boolean. Treat release/production as
        # non-debug while preserving normal pydantic boolean parsing.
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"release", "production", "false", "0", "no", "off"}:
                return False
            if normalized in {"debug", "development", "true", "1", "yes", "on"}:
                return True
        return value

    @property
    def runtime_profile(self) -> RuntimeProfile:
        """Return the validated runtime profile."""
        return self.RUNTIME_PROFILE

    @property
    def app_data_dir(self) -> Path:
        """Return the configured or platform-default user data directory."""
        if self.APP_DATA_DIR is not None:
            return self.APP_DATA_DIR.expanduser()
        return get_app_data_dir()

    @property
    def sqlite_database_path(self) -> Path:
        """Return the configured or platform-default SQLite database path."""
        if self.SQLITE_PATH is not None:
            return self.SQLITE_PATH.expanduser()
        return get_sqlite_path(app_data_dir=self.app_data_dir)

    @property
    def storage_dir(self) -> Path:
        if self.STORAGE_ROOT:
            return Path(self.STORAGE_ROOT).expanduser()
        return get_storage_dir(app_data_dir=self.app_data_dir)

    @property
    def logs_dir(self) -> Path:
        return get_logs_dir(app_data_dir=self.app_data_dir)

    @property
    def database_url(self) -> str:
        """Return the database URL selected by the active runtime profile."""
        if self.runtime_profile is RuntimeProfile.DESKTOP:
            return sqlite_url(self.sqlite_database_path)
        return self.DATABASE_URL

    @property
    def is_development(self) -> bool:
        return self.ENVIRONMENT == "development"

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"


# Singleton instance
settings = Settings()

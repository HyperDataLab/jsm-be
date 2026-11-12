import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy import (
    Enum as SQLEnum,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

JSONType = JSON().with_variant(JSONB, "postgresql")


class JobStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class Journal(Base):
    __tablename__ = "journals"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    openalex_id: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    issn_l: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)
    issns: Mapped[list[str] | None] = mapped_column(JSONType, nullable=True)
    publisher: Mapped[str | None] = mapped_column(String(255), nullable=True)
    homepage_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    works_count: Mapped[int | None] = mapped_column(Integer, nullable=True, default=0)
    cited_by_count: Mapped[int | None] = mapped_column(Integer, nullable=True, default=0)
    field: Mapped[str | None] = mapped_column(String(255), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    # Relationships
    configurations = relationship(
        "JournalConfiguration", back_populates="journal", cascade="all, delete-orphan"
    )
    jobs = relationship("AnalysisJob", back_populates="journal", cascade="all, delete-orphan")


class JournalConfiguration(Base):
    __tablename__ = "journal_configurations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    journal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("journals.id", ondelete="CASCADE"), nullable=False
    )

    domain: Mapped[str] = mapped_column(String(100), nullable=False)
    year_from: Mapped[int] = mapped_column(Integer, nullable=False, default=2021)
    year_to: Mapped[int] = mapped_column(Integer, nullable=False, default=2025)
    target_articles: Mapped[int] = mapped_column(Integer, nullable=False, default=300)
    reference_corpus_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reference_corpus_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    # Relationships
    journal = relationship("Journal", back_populates="configurations")
    jobs = relationship("AnalysisJob", back_populates="configuration", cascade="all, delete-orphan")


class AnalysisJob(Base):
    __tablename__ = "analysis_jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    journal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("journals.id", ondelete="CASCADE"), nullable=False
    )
    configuration_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("journal_configurations.id", ondelete="CASCADE"),
        nullable=False,
    )

    status: Mapped[JobStatus] = mapped_column(
        SQLEnum(JobStatus), default=JobStatus.PENDING, nullable=False, index=True
    )
    current_step: Mapped[str] = mapped_column(String(100), default="QUEUED", nullable=False)
    progress: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    # Relationships
    journal = relationship("Journal", back_populates="jobs")
    configuration = relationship("JournalConfiguration", back_populates="jobs")
    articles = relationship("JobArticle", back_populates="job", cascade="all, delete-orphan")

    @property
    def metrics(self) -> dict[str, Any] | None:
        return getattr(self, "_metrics", None)

    @metrics.setter
    def metrics(self, value: dict[str, Any] | None) -> None:
        self._metrics = value


class ArticleStatus(StrEnum):
    HARVESTED = "HARVESTED"
    FETCHED = "FETCHED"
    PARSED = "PARSED"
    NORMALIZED = "NORMALIZED"
    FAILED = "FAILED"


class JobArticle(Base):
    __tablename__ = "job_articles"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("analysis_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    journal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("journals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    doi: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    volume: Mapped[str | None] = mapped_column(String(50), nullable=True)
    issue: Mapped[str | None] = mapped_column(String(50), nullable=True)
    article_type: Mapped[str] = mapped_column(String(50), default="article", nullable=False)
    license: Mapped[str | None] = mapped_column(String(100), nullable=True)
    oa_url: Mapped[str | None] = mapped_column(Text, nullable=True)

    status: Mapped[ArticleStatus] = mapped_column(
        SQLEnum(ArticleStatus),
        default=ArticleStatus.HARVESTED,
        nullable=False,
        index=True,
    )
    raw_storage_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)
    parsed_data: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    normalized_data: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    # Relationships
    job = relationship("AnalysisJob", back_populates="articles")
    journal = relationship("Journal")

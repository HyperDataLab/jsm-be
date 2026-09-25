import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class AnalysisStatus(StrEnum):
    NOT_ANALYZED = "NOT_ANALYZED"
    ANALYZING = "ANALYZING"
    ANALYZED = "ANALYZED"
    FAILED = "FAILED"


# ── OpenAlex Schemas ─────────────────────────────────────────────
class OpenAlexJournalItem(BaseModel):
    openalex_id: str
    title: str
    issn_l: str | None = None
    issns: list[str] = []
    publisher: str | None = None
    homepage_url: str | None = None
    works_count: int = 0
    cited_by_count: int = 0

    # Local DB status fields
    analysis_status: AnalysisStatus = AnalysisStatus.NOT_ANALYZED
    is_imported: bool = False
    journal_id: uuid.UUID | None = None
    has_configuration: bool = False
    latest_configuration_id: uuid.UUID | None = None
    latest_job_id: uuid.UUID | None = None
    latest_job_status: str | None = None


class OpenAlexSearchResponse(BaseModel):
    items: list[OpenAlexJournalItem]
    total_count: int
    page: int
    per_page: int


# ── Journal Schemas ──────────────────────────────────────────────
class JournalImportRequest(BaseModel):
    openalex_id: str
    title: str
    issn_l: str | None = None
    issns: list[str] = []
    publisher: str | None = None
    homepage_url: str | None = None
    works_count: int = 0
    cited_by_count: int = 0


class JournalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    openalex_id: str
    title: str
    issn_l: str | None = None
    issns: list[str] | None = None
    publisher: str | None = None
    homepage_url: str | None = None
    works_count: int | None = 0
    cited_by_count: int | None = 0
    created_at: datetime
    updated_at: datetime


class AvailableTargetJournalResponse(BaseModel):
    id: uuid.UUID
    title: str
    name: str
    issn: str | None = None
    issn_l: str | None = None
    issns: list[str] | None = None
    publisher: str | None = None
    style_profile_available: bool
    total_articles_analyzed: int
    median_sentence_length: float | None = None
    passive_voice_rate: float | None = None
    we_subject_rate: float | None = None
    required_rhetorical_moves: list[str] = Field(default_factory=list)


# ── Journal Configuration Schemas ────────────────────────────────
class JournalConfigurationCreate(BaseModel):
    journal_id: uuid.UUID | None = None
    openalex_journal: JournalImportRequest | None = None

    domain: str = Field(..., description="E.g. Software Engineering, Computer Science")
    year_from: int = Field(default=2021, ge=1900, le=2100)
    year_to: int = Field(default=2025, ge=1900, le=2100)
    target_articles: int = Field(default=300, ge=10, le=5000)
    reference_corpus_name: str | None = Field(default="Other Software Engineering Journals")
    is_active: bool = True


class JournalConfigurationUpdate(BaseModel):
    domain: str | None = None
    year_from: int | None = None
    year_to: int | None = None
    target_articles: int | None = None
    reference_corpus_name: str | None = None
    is_active: bool | None = None


class JournalConfigurationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    journal_id: uuid.UUID
    domain: str
    year_from: int
    year_to: int
    target_articles: int
    reference_corpus_name: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    journal: JournalResponse | None = None


# ── Analysis Job Schemas ─────────────────────────────────────────
class AnalysisJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    journal_id: uuid.UUID
    configuration_id: uuid.UUID
    status: str
    current_step: str
    progress: float
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    journal: JournalResponse | None = None


class JobMetricsResponse(BaseModel):
    total_articles: int = 0
    harvested: int = 0
    fetched: int = 0
    parsed: int = 0
    normalized: int = 0
    failed: int = 0


class JobArticleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_id: uuid.UUID
    journal_id: uuid.UUID
    doi: str
    title: str
    year: int | None = None
    volume: str | None = None
    issue: str | None = None
    article_type: str = "article"
    license: str | None = None
    oa_url: str | None = None
    status: str
    raw_storage_path: str | None = None
    checksum: str | None = None
    error_message: str | None = None
    retry_count: int = 0
    created_at: datetime
    updated_at: datetime

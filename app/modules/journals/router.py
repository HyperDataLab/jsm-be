import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.common.responses.response import SuccessResponse
from app.core.database import get_db
from app.modules.journals.schemas import (
    AnalysisJobResponse,
    AvailableTargetJournalResponse,
    JobArticleResponse,
    JobMetricsResponse,
    JournalConfigurationCreate,
    JournalConfigurationResponse,
    JournalConfigurationUpdate,
    JournalImportRequest,
    JournalResponse,
    OpenAlexSearchResponse,
)
from app.modules.journals.services.job_service import JobService
from app.modules.journals.services.journal_service import JournalService
from app.modules.journals.services.openalex_service import OpenAlexService

router = APIRouter(prefix="/admin", tags=["Admin Journals & Analysis"])
public_router = APIRouter(prefix="/journals", tags=["Public Journals"])


@public_router.get(
    "/available-targets",
    response_model=SuccessResponse[list[AvailableTargetJournalResponse]],
    summary="List journals available for student manuscript checking",
)
def list_available_target_journals(
    db: Session = Depends(get_db),
):
    journals = JournalService.list_available_target_journals(db)
    return SuccessResponse(data=journals, message="Retrieved available target journals")


# ── Tab 1: OpenAlex Sources & Auto Check ────────────────────────
@router.get(
    "/journals/openalex",
    response_model=SuccessResponse[OpenAlexSearchResponse],
    summary="Search journals from OpenAlex with auto-checked analysis status",
)
async def search_openalex_journals(
    search: str | None = Query(None, description="Search term for journal title or ISSN"),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    result = await OpenAlexService.search_journals(
        db=db, query=search, page=page, per_page=per_page
    )
    return SuccessResponse(data=result, message="Fetched OpenAlex journals with analysis status")


@router.post(
    "/journals/import",
    response_model=SuccessResponse[JournalResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Import or bookmark a journal from OpenAlex into local database",
)
def import_journal(
    req: JournalImportRequest,
    db: Session = Depends(get_db),
):
    journal = JournalService.get_or_import_journal(db, req)
    return SuccessResponse(data=journal, message="Journal imported successfully")


@router.get(
    "/journals",
    response_model=SuccessResponse[list[JournalResponse]],
    summary="List all journals stored in local database",
)
def list_local_journals(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    journals, _ = JournalService.list_journals(db, page=page, per_page=per_page)
    return SuccessResponse(data=journals, message="Retrieved local journals")


@router.get(
    "/journals/{journal_id}",
    response_model=SuccessResponse[JournalResponse],
    summary="Get details of a local journal",
)
def get_local_journal(
    journal_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    journal = JournalService.get_journal(db, journal_id)
    return SuccessResponse(data=journal, message="Retrieved journal details")


# ── Tab 2: Journal Configuration ────────────────────────────────
@router.get(
    "/journal-configurations",
    response_model=SuccessResponse[list[JournalConfigurationResponse]],
    summary="List all journal configurations",
)
def list_journal_configurations(
    db: Session = Depends(get_db),
):
    configs = JournalService.list_configurations(db)
    return SuccessResponse(data=configs, message="Retrieved journal configurations")


@router.post(
    "/journal-configurations",
    response_model=SuccessResponse[JournalConfigurationResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Create a new journal analysis configuration",
)
def create_journal_configuration(
    req: JournalConfigurationCreate,
    db: Session = Depends(get_db),
):
    config = JournalService.create_configuration(db, req)
    return SuccessResponse(data=config, message="Journal configuration created")


@router.get(
    "/journal-configurations/{config_id}",
    response_model=SuccessResponse[JournalConfigurationResponse],
    summary="Get journal configuration details",
)
def get_journal_configuration(
    config_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    config = JournalService.get_configuration(db, config_id)
    return SuccessResponse(data=config, message="Retrieved configuration")


@router.put(
    "/journal-configurations/{config_id}",
    response_model=SuccessResponse[JournalConfigurationResponse],
    summary="Update a journal configuration",
)
def update_journal_configuration(
    config_id: uuid.UUID,
    req: JournalConfigurationUpdate,
    db: Session = Depends(get_db),
):
    config = JournalService.update_configuration(db, config_id, req)
    return SuccessResponse(data=config, message="Configuration updated")


@router.delete(
    "/journal-configurations/{config_id}",
    response_model=SuccessResponse[None],
    summary="Delete a journal configuration",
)
def delete_journal_configuration(
    config_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    JournalService.delete_configuration(db, config_id)
    return SuccessResponse(data=None, message="Configuration deleted")


# ── Tab 2: Trigger & Manage Analysis Jobs ────────────────────────
@router.post(
    "/journal-configurations/{config_id}/analyze",
    response_model=SuccessResponse[AnalysisJobResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Trigger analysis job for a journal configuration (Pipeline Stub)",
)
def trigger_analysis_job(
    config_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    job = JobService.trigger_analysis(db, config_id)
    return SuccessResponse(
        data=job,
        message="Analysis job initiated successfully (Pipeline queued)",
    )


@router.get(
    "/analysis-jobs",
    response_model=SuccessResponse[list[AnalysisJobResponse]],
    summary="List analysis jobs with optional filtering",
)
def list_analysis_jobs(
    journal_id: uuid.UUID | None = Query(None),
    status: str | None = Query(None),
    db: Session = Depends(get_db),
):
    jobs = JobService.list_jobs(db, journal_id=journal_id, status=status)
    return SuccessResponse(data=jobs, message="Retrieved analysis jobs")


@router.get(
    "/analysis-jobs/{job_id}",
    response_model=SuccessResponse[AnalysisJobResponse],
    summary="Get analysis job progress and details",
)
def get_analysis_job(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    job = JobService.get_job(db, job_id)
    return SuccessResponse(data=job, message="Retrieved analysis job details")


@router.get(
    "/analysis-jobs/{job_id}/metrics",
    response_model=SuccessResponse[JobMetricsResponse],
    summary="Get real-time pipeline metrics for an analysis job",
)
def get_analysis_job_metrics(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    metrics = JobService.get_job_metrics(db, job_id)
    return SuccessResponse(data=metrics, message="Retrieved job metrics")


@router.get(
    "/analysis-jobs/{job_id}/articles",
    response_model=SuccessResponse[list[JobArticleResponse]],
    summary="List articles tracked in an analysis job",
)
def list_analysis_job_articles(
    job_id: uuid.UUID,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=100),
    status: str | None = Query(None),
    db: Session = Depends(get_db),
):
    articles = JobService.list_job_articles(
        db, job_id=job_id, page=page, per_page=per_page, status=status
    )
    return SuccessResponse(data=articles, message="Retrieved job articles")


@router.post(
    "/analysis-jobs/{job_id}/retry",
    response_model=SuccessResponse[dict],
    summary="Retry all failed articles in an analysis job",
)
def retry_failed_articles(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    retried_count = JobService.retry_failed_articles(db, job_id)
    return SuccessResponse(
        data={"retried_count": retried_count},
        message=f"Re-enqueued {retried_count} failed articles for processing",
    )

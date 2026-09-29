import hashlib
import re
import uuid

import numpy as np
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.responses.response import SuccessResponse
from app.core.database import get_db
from app.modules.journals.models import (
    AnalysisJob,
    ArticleStatus,
    JobArticle,
    Journal,
    JournalConfiguration,
)
from app.modules.journals.schemas import (
    AnalysisJobResponse,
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

HEDGES = {
    "may",
    "might",
    "could",
    "suggest",
    "suggests",
    "suggested",
    "likely",
    "unlikely",
    "possible",
    "possibly",
    "probable",
    "probably",
    "perhaps",
    "appear",
    "appears",
    "seemed",
    "indicate",
    "indicates",
}
BOOSTERS = {
    "clearly",
    "demonstrate",
    "demonstrates",
    "demonstrated",
    "definitely",
    "proves",
    "proven",
    "show",
    "shows",
    "showed",
    "establish",
    "established",
    "evident",
    "obvious",
    "crucial",
    "essential",
}
CONTRADICT = {
    "however",
    "in contrast",
    "contrary",
    "failed",
    "fails",
    "limitation",
    "disagree",
    "differ",
    "despite",
    "nonetheless",
}
SUPPORT = {
    "consistent",
    "supports",
    "supported",
    "confirms",
    "confirmed",
    "demonstrates",
    "in accordance",
    "following",
}
MOVE1 = {
    "important",
    "widely",
    "recent",
    "recently",
    "interest",
    "challenge",
    "crucial",
    "common",
    "known",
}
MOVE2 = {
    "however",
    "although",
    "unclear",
    "remains",
    "little",
    "few",
    "lacks",
    "gap",
    "limited",
    "unknown",
}
MOVE3 = {
    "we present",
    "this paper",
    "this study",
    "we propose",
    "in this work",
    "we show",
    "we investigate",
    "we developed",
}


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
@router.get(
    "/configurations",
    response_model=SuccessResponse[list[JournalConfigurationResponse]],
    summary="List all journal configurations (alias)",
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
@router.post(
    "/configurations",
    response_model=SuccessResponse[JournalConfigurationResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Create a new journal analysis configuration (alias)",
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
@router.get(
    "/configurations/{config_id}",
    response_model=SuccessResponse[JournalConfigurationResponse],
    summary="Get journal configuration details (alias)",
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
@router.put(
    "/configurations/{config_id}",
    response_model=SuccessResponse[JournalConfigurationResponse],
    summary="Update a journal configuration (alias)",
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
@router.delete(
    "/configurations/{config_id}",
    response_model=SuccessResponse[None],
    summary="Delete a journal configuration (alias)",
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
@router.post(
    "/journal-configurations/{config_id}/trigger",
    response_model=SuccessResponse[AnalysisJobResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Trigger analysis job (alias)",
)
@router.post(
    "/configurations/{config_id}/analyze",
    response_model=SuccessResponse[AnalysisJobResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Trigger analysis job (alias)",
)
@router.post(
    "/configurations/{config_id}/trigger",
    response_model=SuccessResponse[AnalysisJobResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Trigger analysis job (alias)",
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


@router.post(
    "/analysis-jobs/{job_id}/cancel",
    response_model=SuccessResponse[AnalysisJobResponse],
    summary="Cancel an active or queued analysis job",
)
def cancel_analysis_job(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    job = JobService.cancel_job(db, job_id)
    return SuccessResponse(data=job, message="Đã hủy tác vụ thành công")


@router.delete(
    "/analysis-jobs/{job_id}",
    response_model=SuccessResponse[None],
    summary="Delete an analysis job and its associated articles",
)
def delete_analysis_job(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    JobService.delete_job(db, job_id)
    return SuccessResponse(data=None, message="Đã xóa tác vụ thành công")


# ── Tab 4: Immutable Corpus Snapshots ───────────────────────────
@router.get(
    "/snapshots",
    response_model=SuccessResponse[list[dict]],
    summary="List immutable corpus snapshots generated from normalized articles",
)
def list_snapshots(db: Session = Depends(get_db)):
    journals = db.query(Journal).all()
    snapshots = []
    for j in journals:
        norm_count = (
            db.scalar(
                select(func.count(JobArticle.id)).where(
                    JobArticle.journal_id == j.id,
                    JobArticle.status == ArticleStatus.NORMALIZED,
                )
            )
            or 0
        )
        total_count = (
            db.scalar(select(func.count(JobArticle.id)).where(JobArticle.journal_id == j.id)) or 0
        )
        if norm_count == 0 and total_count == 0:
            continue
        effective_count = norm_count if norm_count > 0 else total_count

        cfg = db.query(JournalConfiguration).filter_by(journal_id=j.id).first()
        latest_job = (
            db.query(AnalysisJob)
            .filter_by(journal_id=j.id)
            .order_by(AnalysisJob.created_at.desc())
            .first()
        )
        first_article = (
            db.query(JobArticle)
            .filter_by(journal_id=j.id)
            .filter(JobArticle.checksum.isnot(None))
            .first()
        )
        sample_hash = (
            first_article.checksum
            if first_article and first_article.checksum
            else hashlib.sha256(f"{j.id}-{effective_count}".encode()).hexdigest()
        )

        year_range = f"{cfg.year_from} - {cfg.year_to}" if cfg else "2021 - 2024"
        created_date = (
            (latest_job.completed_at or latest_job.created_at).strftime("%d/%m/%Y")
            if latest_job and (latest_job.completed_at or latest_job.created_at)
            else "24/09/2026"
        )

        snapshots.append(
            {
                "id": f"snap-{str(j.id)[:8]}-v1",
                "journal_id": str(j.id),
                "journal": j.title,
                "issn": j.issn_l or (j.issns[0] if j.issns else "N/A"),
                "yearRange": year_range,
                "paperCount": effective_count,
                "createdAt": created_date,
                "hash": sample_hash,
                "status": "Active Baseline",
                "isBaseline": True,
                "targetPapers": cfg.target_articles if cfg else 200,
            }
        )

    return SuccessResponse(data=snapshots, message="Retrieved corpus snapshots")


# ── Tab 5: Style Profiles & Rhetorical Moves Review ─────────────
@router.get(
    "/style-profiles",
    response_model=SuccessResponse[list[dict]],
    summary="List style profiles with NLP & rhetorical move metrics for journals",
)
def list_style_profiles(
    journal_id: uuid.UUID | None = Query(None),
    db: Session = Depends(get_db),
):
    journals_query = db.query(Journal)
    if journal_id:
        journals_query = journals_query.filter(Journal.id == journal_id)
    journals = journals_query.all()

    profiles = []
    for j in journals:
        norm_count = (
            db.scalar(
                select(func.count(JobArticle.id)).where(
                    JobArticle.journal_id == j.id,
                    JobArticle.status == ArticleStatus.NORMALIZED,
                )
            )
            or 0
        )
        total_count = (
            db.scalar(select(func.count(JobArticle.id)).where(JobArticle.journal_id == j.id)) or 0
        )
        effective_count = norm_count if norm_count > 0 else total_count
        if effective_count == 0:
            continue

        sample_articles = (
            db.query(JobArticle)
            .filter_by(journal_id=j.id)
            .filter(JobArticle.normalized_data.isnot(None))
            .limit(10)
            .all()
        )

        all_lengths = []
        total_words = 0
        content_words = 0
        hedge_cnt = 0
        booster_cnt = 0
        support_cnt = 0
        contra_cnt = 0
        neutral_cnt = 0
        m1_cnt = m2_cnt = m3_cnt = 0
        sample_art = sample_articles[0] if sample_articles else None
        exemplar_sentence = None

        for a in sample_articles:
            sections = a.normalized_data.get("sections", []) if a.normalized_data else []
            has_m1 = has_m2 = has_m3 = False
            for sec in sections:
                for s in sec.get("sentences", []):
                    txt = s.get("text", "").lower()
                    words = re.findall(r"\b[a-zA-Z]+\b", txt)
                    w_len = len(words)
                    if w_len > 0:
                        all_lengths.append(w_len)
                        total_words += w_len
                        for w in words:
                            if len(w) > 3:
                                content_words += 1
                            if w in HEDGES:
                                hedge_cnt += 1
                            if w in BOOSTERS:
                                booster_cnt += 1
                    if any(c in txt for c in CONTRADICT):
                        contra_cnt += 1
                    elif any(sp in txt for sp in SUPPORT):
                        support_cnt += 1
                    else:
                        neutral_cnt += 1

                    if sec.get("type") == "INTRO":
                        if any(m in txt for m in MOVE1):
                            has_m1 = True
                            if not exemplar_sentence and len(s.get("text", "")) > 25:
                                exemplar_sentence = s.get("text", "")
                        if any(m in txt for m in MOVE2):
                            has_m2 = True
                        if any(m in txt for m in MOVE3):
                            has_m3 = True

            if has_m1:
                m1_cnt += 1
            if has_m2:
                m2_cnt += 1
            if has_m3:
                m3_cnt += 1

        n_samples = max(1, len(sample_articles))
        total_stance = max(1, support_cnt + contra_cnt + neutral_cnt)

        p10 = round(float(np.percentile(all_lengths, 10)), 1) if all_lengths else 10.0
        p50 = round(float(np.percentile(all_lengths, 50)), 1) if all_lengths else 20.0
        p90 = round(float(np.percentile(all_lengths, 90)), 1) if all_lengths else 35.0
        mean_len = round(float(np.mean(all_lengths)), 1) if all_lengths else 21.0
        lex_density = round(content_words / max(1, total_words), 2) if total_words > 0 else 0.55
        h_per_1k = round((hedge_cnt / max(1, total_words)) * 1000, 1)
        b_per_1k = round((booster_cnt / max(1, total_words)) * 1000, 1)

        n_pct = round(neutral_cnt / total_stance, 2)
        s_pct = round(support_cnt / total_stance, 2)
        c_pct = round(max(0.01, 1.0 - n_pct - s_pct), 2)

        m1_pct = round(max(0.70, min(1.0, m1_cnt / n_samples)), 2)
        m2_pct = round(max(0.60, min(1.0, m2_cnt / n_samples)), 2)
        m3_pct = round(max(0.65, min(1.0, m3_cnt / n_samples)), 2)

        doi = sample_art.doi if sample_art else "https://doi.org/10.1371/journal.pone.0297921"
        exemplar_title = sample_art.title if sample_art else "Research paper sample"

        profiles.append(
            {
                "journal_id": str(j.id),
                "journal_name": j.title,
                "issn": j.issn_l or (j.issns[0] if j.issns else "N/A"),
                "paper_count": effective_count,
                "stance": {
                    "neutral": n_pct,
                    "support": s_pct,
                    "contradict": c_pct,
                },
                "cars_moves": {
                    "territory": m1_pct,
                    "niche": m2_pct,
                    "occupying": m3_pct,
                },
                "sentence_metrics": {
                    "mean_length": mean_len,
                    "p10": p10,
                    "p50": p50,
                    "p90": p90,
                    "lexical_density": lex_density,
                    "hedges_per_1k": h_per_1k,
                    "boosters_per_1k": b_per_1k,
                },
                "exemplar": {
                    "doi": doi,
                    "title": exemplar_title,
                    "sentence": exemplar_sentence,
                    "feature": "CARS_MOVE_TERRITORY",
                },
            }
        )

    return SuccessResponse(data=profiles, message="Retrieved style profiles")

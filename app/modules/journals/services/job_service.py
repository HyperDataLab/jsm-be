import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.common.exceptions.http_exceptions import NotFoundException
from app.core.config import settings
from app.modules.journals.models import (
    AnalysisJob,
    ArticleStatus,
    JobArticle,
    JobStatus,
    JournalConfiguration,
)
from app.pipeline.queue import get_pipeline_queue
from app.pipeline.runner import run_pipeline_for_job

logger = logging.getLogger(__name__)


class JobService:
    @staticmethod
    def trigger_analysis(db: Session, config_id: uuid.UUID) -> AnalysisJob:
        config = db.get(JournalConfiguration, config_id)
        if not config:
            raise NotFoundException(f"Configuration with ID {config_id} not found")

        job = AnalysisJob(
            journal_id=config.journal_id,
            configuration_id=config.id,
            status=JobStatus.PENDING,
            current_step="QUEUED",
            progress=0.0,
            started_at=datetime.now(UTC),
        )
        db.add(job)
        db.flush()
        profile = getattr(settings, "RUNTIME_PROFILE", "server")
        profile = getattr(profile, "value", profile)
        if str(profile).lower() == "desktop":
            from app.pipeline.queue import get_local_pipeline_queue

            get_local_pipeline_queue().enqueue_in_session(db, str(job.id))
        db.commit()
        db.refresh(job)

        if str(profile).lower() != "desktop":
            # Enqueue into RQ analysis_pipeline queue for the server profile.
            try:
                queue = get_pipeline_queue()
                queue.enqueue(
                    run_pipeline_for_job, str(job.id), job_timeout=settings.RQ_JOB_TIMEOUT
                )
                logger.info(
                    f"[JobService] Successfully enqueued job {job.id} to RQ analysis_pipeline"
                )
            except Exception as e:
                logger.error(
                    f"[JobService] Redis/RQ unavailable, executing pipeline asynchronously or fallback: {e}"
                )

        return job

    @staticmethod
    def list_jobs(
        db: Session, journal_id: uuid.UUID | None = None, status: str | None = None
    ) -> list[AnalysisJob]:
        stmt = select(AnalysisJob).options(joinedload(AnalysisJob.journal))
        if journal_id:
            stmt = stmt.where(AnalysisJob.journal_id == journal_id)
        if status:
            stmt = stmt.where(AnalysisJob.status == status)
        stmt = stmt.order_by(AnalysisJob.created_at.desc())
        jobs = list(db.scalars(stmt).all())
        if not jobs:
            return []

        # Batch query article metrics for all returned jobs
        job_ids = [j.id for j in jobs]
        metrics_stmt = (
            select(JobArticle.job_id, JobArticle.status, func.count(JobArticle.id))
            .where(JobArticle.job_id.in_(job_ids))
            .group_by(JobArticle.job_id, JobArticle.status)
        )
        counts_by_job: dict[uuid.UUID, dict[str, int]] = {j.id: {} for j in jobs}
        for row in db.execute(metrics_stmt).all():
            j_id, st, cnt = row[0], row[1], row[2]
            counts_by_job[j_id][st] = int(cnt)

        for job in jobs:
            c = counts_by_job.get(job.id, {})
            tot = sum(c.values())
            job.metrics = {
                "total_articles": tot,
                "harvested": c.get(ArticleStatus.HARVESTED, 0),
                "fetched": c.get(ArticleStatus.FETCHED, 0),
                "parsed": c.get(ArticleStatus.PARSED, 0),
                "normalized": c.get(ArticleStatus.NORMALIZED, 0),
                "failed": c.get(ArticleStatus.FAILED, 0),
            }
        return jobs

    @staticmethod
    def get_job(db: Session, job_id: uuid.UUID) -> AnalysisJob:
        stmt = (
            select(AnalysisJob)
            .options(joinedload(AnalysisJob.journal))
            .where(AnalysisJob.id == job_id)
        )
        job = db.scalar(stmt)
        if not job:
            raise NotFoundException(f"Analysis job with ID {job_id} not found")
        job.metrics = JobService.get_job_metrics(db, job_id)
        return job

    @staticmethod
    def get_job_metrics(db: Session, job_id: uuid.UUID) -> dict:
        job = db.get(AnalysisJob, job_id)
        if not job:
            raise NotFoundException(f"Analysis job with ID {job_id} not found")
        stmt = (
            select(JobArticle.status, func.count(JobArticle.id))
            .where(JobArticle.job_id == job_id)
            .group_by(JobArticle.status)
        )
        raw_counts = db.execute(stmt).all()
        counts: dict[Any, int] = {row[0]: int(row[1]) for row in raw_counts}

        total = sum(counts.values())
        return {
            "total_articles": total,
            "harvested": counts.get(ArticleStatus.HARVESTED, 0),
            "fetched": counts.get(ArticleStatus.FETCHED, 0),
            "parsed": counts.get(ArticleStatus.PARSED, 0),
            "normalized": counts.get(ArticleStatus.NORMALIZED, 0),
            "failed": counts.get(ArticleStatus.FAILED, 0),
        }

    @staticmethod
    def list_job_articles(
        db: Session, job_id: uuid.UUID, page: int = 1, per_page: int = 50, status: str | None = None
    ) -> list[JobArticle]:
        stmt = select(JobArticle).where(JobArticle.job_id == job_id)
        if status:
            stmt = stmt.where(JobArticle.status == status)
        stmt = (
            stmt.order_by(JobArticle.created_at.asc()).offset((page - 1) * per_page).limit(per_page)
        )
        return list(db.scalars(stmt).all())

    @staticmethod
    def retry_failed_articles(db: Session, job_id: uuid.UUID) -> int:
        job = JobService.get_job(db, job_id)
        stmt = select(JobArticle).where(
            JobArticle.job_id == job_id, JobArticle.status == ArticleStatus.FAILED
        )
        failed_articles = list(db.scalars(stmt).all())
        for article in failed_articles:
            article.status = ArticleStatus.HARVESTED
            article.retry_count += 1
            article.error_message = None

        job.status = JobStatus.PENDING
        job.current_step = "QUEUED"
        job.error_message = None
        profile = getattr(settings, "RUNTIME_PROFILE", "server")
        profile = getattr(profile, "value", profile)
        if str(profile).lower() == "desktop":
            from app.pipeline.queue import get_local_pipeline_queue

            get_local_pipeline_queue().enqueue_in_session(db, str(job.id))
        db.commit()

        if str(profile).lower() != "desktop":
            # Re-enqueue the same full runner for the server profile.
            try:
                queue = get_pipeline_queue()
                queue.enqueue(
                    run_pipeline_for_job, str(job.id), job_timeout=settings.RQ_JOB_TIMEOUT
                )
                logger.info(f"[JobService] Successfully re-enqueued retry for job {job.id}")
            except Exception as e:
                logger.error(f"[JobService] Enqueue retry error: {e}")

        return len(failed_articles)

    @staticmethod
    def cancel_job(db: Session, job_id: uuid.UUID) -> AnalysisJob:
        job = JobService.get_job(db, job_id)
        if job.status not in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED):
            job.status = JobStatus.CANCELLED
            job.completed_at = datetime.now(UTC)
            db.commit()
            db.refresh(job)
        job.metrics = JobService.get_job_metrics(db, job_id)
        return job

    @staticmethod
    def delete_job(db: Session, job_id: uuid.UUID) -> None:
        job = db.get(AnalysisJob, job_id)
        if not job:
            raise NotFoundException(f"Analysis job with ID {job_id} not found")
        db.delete(job)
        db.commit()

import logging
import uuid
from datetime import UTC, datetime

from app.common.exceptions.http_exceptions import ConflictException, NotFoundException
from app.core.config import settings
from app.core.offline import ensure_openalex_available
from app.db.repositories.base import FirestoreDocument
from app.db.repositories.job_article_repo import job_article_repo
from app.db.repositories.job_repo import job_repo
from app.db.repositories.journal_config_repo import journal_config_repo
from app.db.repositories.journal_repo import journal_repo
from app.modules.journals.models import ArticleStatus, JobStatus
from app.pipeline.queue import enqueue_pipeline_job, get_pipeline_queue
from app.pipeline.runner import run_pipeline_for_job

logger = logging.getLogger(__name__)


class JobService:
    @staticmethod
    def trigger_analysis(config_id: str | uuid.UUID) -> FirestoreDocument:
        if settings.LOCAL_MODE:
            ensure_openalex_available()
        config = journal_config_repo.get_by_id(str(config_id))
        if not config:
            raise NotFoundException(f"Configuration with ID {config_id} not found")

        job_id = str(uuid.uuid4())
        data = {
            "journal_id": config.journal_id,
            "configuration_id": config.id,
            "status": JobStatus.PENDING,
            "current_step": "QUEUED",
            "progress": 0.0,
            "started_at": datetime.now(UTC).isoformat(),
        }
        job = job_repo.create(job_id, data)

        try:
            if settings.LOCAL_MODE:
                enqueue_pipeline_job(str(job.id))
            else:
                get_pipeline_queue().enqueue(
                    run_pipeline_for_job, str(job.id), job_timeout=settings.RQ_JOB_TIMEOUT
                )
            logger.info(f"[JobService] Enqueued analysis job {job.id}")
        except Exception as e:
            logger.error(
                f"[JobService] Redis/RQ unavailable, executing pipeline asynchronously or fallback: {e}"
            )

        return job

    @staticmethod
    def list_jobs(
        journal_id: str | uuid.UUID | None = None, status: str | None = None
    ) -> list[FirestoreDocument]:
        jobs, _ = job_repo.list_jobs(
            journal_id=str(journal_id) if journal_id else None, per_page=1000
        )

        if status:
            jobs = [j for j in jobs if j.get("status") == status]

        for job in jobs:
            j = journal_repo.get_by_id(str(job.journal_id))
            job.journal = j.to_dict() if j else None
            config = journal_config_repo.get_by_id(str(job.configuration_id))
            target = int(config.get("target_articles") or 300) if config else 300
            job.metrics = JobService.get_job_metrics(str(job.id), target_articles=target)

        return jobs

    @staticmethod
    def get_job(job_id: str | uuid.UUID) -> FirestoreDocument:
        job = job_repo.get_by_id(str(job_id))
        if not job:
            raise NotFoundException(f"Analysis job with ID {job_id} not found")

        j = journal_repo.get_by_id(str(job.journal_id))
        job.journal = j.to_dict() if j else None
        config = journal_config_repo.get_by_id(str(job.configuration_id))
        target = int(config.get("target_articles") or 300) if config else 300
        job.metrics = JobService.get_job_metrics(str(job_id), target_articles=target)
        return job

    @staticmethod
    def get_job_metrics(
        job_id: str | uuid.UUID, target_articles: int | None = None
    ) -> dict:
        articles = job_article_repo.list_by_job(str(job_id))
        if target_articles is None:
            job = job_repo.get_by_id(str(job_id))
            configuration = (
                journal_config_repo.get_by_id(str(job.configuration_id)) if job else None
            )
            target_articles = (
                int(configuration.get("target_articles") or 300) if configuration else 300
            )
        counts: dict[str, int] = {}
        for a in articles:
            st = str(a.get("status", ""))
            counts[st] = counts.get(st, 0) + 1

        return {
            "total_articles": len(articles),
            "target_articles": target_articles,
            "harvested": counts.get(ArticleStatus.HARVESTED, 0),
            "fetched": counts.get(ArticleStatus.FETCHED, 0),
            "parsed": counts.get(ArticleStatus.PARSED, 0),
            "normalized": counts.get(ArticleStatus.NORMALIZED, 0),
            "failed": counts.get(ArticleStatus.FAILED, 0),
        }

    @staticmethod
    def list_job_articles(
        job_id: str | uuid.UUID, page: int = 1, per_page: int = 50, status: str | None = None
    ) -> list[FirestoreDocument]:
        articles = job_article_repo.list_by_job(str(job_id), status=status)
        articles.sort(key=lambda x: str(x.get("created_at", "")))
        start = (page - 1) * per_page
        return articles[start : start + per_page]

    @staticmethod
    def retry_failed_articles(job_id: str | uuid.UUID) -> int:
        job = job_repo.get_by_id(str(job_id))
        if not job:
            raise NotFoundException(f"Analysis job with ID {job_id} not found")

        if job.status in (JobStatus.PENDING, JobStatus.RUNNING):
            raise ConflictException("This analysis job is already queued or running")

        if job.status == JobStatus.COMPLETED:
            configuration = journal_config_repo.get_by_id(str(job.configuration_id))
            target = int(configuration.get("target_articles") or 300) if configuration else 300
            normalized = job_article_repo.count_by_job_and_status(
                str(job_id), ArticleStatus.NORMALIZED
            )
            if normalized >= target:
                raise ConflictException("This job has already reached its normalized-paper target")

        if settings.LOCAL_MODE:
            ensure_openalex_available()

        failed_articles = job_article_repo.list_by_job(str(job_id), status=ArticleStatus.FAILED)

        updates = []
        for article in failed_articles:
            rc = int(article.get("retry_count") or 0)
            updates.append(
                {
                    "id": str(article.id),
                    "status": ArticleStatus.HARVESTED,
                    "retry_count": rc + 1,
                    "error_message": None,
                }
            )

        # We can update these directly via loop or batch.
        # (Assuming small number for now)
        for upd in updates:
            job_article_repo.update(str(upd["id"]), upd)

        job_repo.update(
            str(job_id),
            {"status": JobStatus.PENDING, "current_step": "QUEUED", "error_message": None},
        )

        try:
            if settings.LOCAL_MODE:
                enqueue_pipeline_job(str(job.id))
            else:
                get_pipeline_queue().enqueue(
                    run_pipeline_for_job, str(job.id), job_timeout=settings.RQ_JOB_TIMEOUT
                )
            logger.info(f"[JobService] Re-enqueued retry for job {job.id}")
        except Exception as e:
            logger.error(f"[JobService] Enqueue retry error: {e}")

        return len(failed_articles)

    @staticmethod
    def cancel_job(job_id: str | uuid.UUID) -> FirestoreDocument:
        job = job_repo.get_by_id(str(job_id))
        if not job:
            raise NotFoundException(f"Analysis job with ID {job_id} not found")

        if job.status not in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED):
            updated_job = job_repo.update(
                str(job_id),
                {"status": JobStatus.CANCELLED, "completed_at": datetime.now(UTC).isoformat()},
            )
            if updated_job:
                job = updated_job

        job.metrics = JobService.get_job_metrics(str(job_id))
        return job

    @staticmethod
    def delete_job(job_id: str | uuid.UUID) -> None:
        job = job_repo.get_by_id(str(job_id))
        if not job:
            raise NotFoundException(f"Analysis job with ID {job_id} not found")
        job_repo.delete(str(job_id))

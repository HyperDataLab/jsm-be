from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from rq import Queue

from app.core.config import settings


def get_redis_connection():
    import redis

    return redis.from_url(settings.REDIS_URL)


def get_pipeline_queue() -> Queue:
    from rq import Queue

    conn = get_redis_connection()
    return Queue("analysis_pipeline", connection=conn)


def enqueue_pipeline_job(job_id: str) -> None:
    if settings.LOCAL_MODE:
        from app.pipeline.local_jobs import enqueue

        enqueue(job_id)
        return

    from app.pipeline.runner import run_pipeline_for_job

    get_pipeline_queue().enqueue(run_pipeline_for_job, job_id, job_timeout=settings.RQ_JOB_TIMEOUT)

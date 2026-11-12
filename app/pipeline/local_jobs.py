"""Single-process persistent job runner used by the installed desktop app."""

import logging
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Lock

from app.core.database import get_session_factory
from app.modules.journals.models import AnalysisJob, JobStatus
from app.pipeline.runner import run_pipeline_for_job

logger = logging.getLogger(__name__)
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="jsm-analysis")
_lock = Lock()
_active: dict[str, Future] = {}


def enqueue(job_id: str) -> None:
    with _lock:
        current = _active.get(job_id)
        if current and not current.done():
            return
        future = _executor.submit(run_pipeline_for_job, job_id)
        _active[job_id] = future
        future.add_done_callback(lambda _future, key=job_id: _forget(key))


def _forget(job_id: str) -> None:
    with _lock:
        _active.pop(job_id, None)


def start_pending_jobs() -> None:
    """Resume work records left pending or running by the previous launch."""
    factory = get_session_factory()
    with factory() as db:
        interrupted = db.query(AnalysisJob).filter(AnalysisJob.status == JobStatus.RUNNING).all()
        for job in interrupted:
            job.status = JobStatus.PENDING
            job.current_step = "QUEUED"
        db.commit()
        pending = db.query(AnalysisJob).filter(AnalysisJob.status == JobStatus.PENDING).all()
        job_ids = [str(job.id) for job in pending]

    for job_id in job_ids:
        enqueue(job_id)
    if job_ids:
        logger.info("Resumed %d local analysis jobs", len(job_ids))


def stop() -> None:
    _executor.shutdown(wait=False, cancel_futures=True)

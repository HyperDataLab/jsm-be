import os
import threading
import time
from pathlib import Path

from app.core.config import settings
from app.pipeline.queue import get_local_pipeline_queue, get_redis_connection
from app.pipeline.runner import run_pipeline_for_job

listen = ["analysis_pipeline"]


def run_worker():
    profile = getattr(settings, "RUNTIME_PROFILE", "server")
    profile = getattr(profile, "value", profile)
    if str(profile).lower() == "desktop":
        return run_local_worker()
    from rq import Worker

    conn = get_redis_connection()
    worker = Worker(listen, connection=conn)
    print(f"[RQ Worker] Started listening on queues: {listen}...")
    worker.work()


def run_local_worker(stop_event=None, poll_seconds: float = 0.5):
    """Run the desktop queue without Redis or another service."""
    ready_file = (
        Path(os.environ["JSM_WORKER_READY_FILE"])
        if os.environ.get("JSM_WORKER_READY_FILE")
        else None
    )
    if ready_file is not None:
        ready_file.unlink(missing_ok=True)

    queue = get_local_pipeline_queue()
    try:
        session_factory = queue.session_factory
        with session_factory() as db:
            queue.reconcile(db)
        from app.pipeline.storage import storage_service

        sweep_staging = getattr(storage_service, "sweep_staging", None)
        if callable(sweep_staging):
            sweep_staging()
        if ready_file is not None:
            ready_file.parent.mkdir(parents=True, exist_ok=True)
            ready_file.write_text("ready\n", encoding="utf-8")

        while stop_event is None or not stop_event.is_set():
            claimed = queue.claim()
            if claimed is None:
                time.sleep(poll_seconds)
                continue
            job_id, generation = claimed
            heartbeat_stop = threading.Event()

            def heartbeat_loop(
                current_job_id=job_id,
                current_generation=generation,
                current_stop=heartbeat_stop,
            ) -> None:
                interval = max(1.0, queue.lease_seconds / 3)
                while not current_stop.wait(interval):
                    if not queue.heartbeat(current_job_id, current_generation):
                        return

            heartbeat_thread = threading.Thread(target=heartbeat_loop, daemon=True)
            heartbeat_thread.start()
            try:
                result = run_pipeline_for_job(
                    job_id,
                    lease_check=lambda current_job_id=job_id, current_generation=generation: (
                        queue.heartbeat(current_job_id, current_generation)
                    ),
                )
                from app.modules.journals.models import AnalysisJob, JobStatus

                with session_factory() as db:
                    job = db.get(AnalysisJob, job_id)
                    failed = job is None or job.status == JobStatus.FAILED
                    error = job.error_message if job is not None else result.get("error")
                if failed:
                    queue.fail(job_id, generation, error or "Pipeline failed")
                else:
                    queue.complete(job_id, generation)
            except Exception as exc:
                queue.fail(job_id, generation, str(exc))
            finally:
                heartbeat_stop.set()
                heartbeat_thread.join(timeout=1)
    finally:
        if ready_file is not None:
            ready_file.unlink(missing_ok=True)


if __name__ == "__main__":
    run_worker()

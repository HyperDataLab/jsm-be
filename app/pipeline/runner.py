import uuid
from datetime import UTC, datetime

from app.core.config import settings
from app.core.database import get_session_factory
from app.modules.journals.models import AnalysisJob, JobStatus
from app.pipeline.stages.fetcher import FetcherStage
from app.pipeline.stages.harvester import HarvesterStage
from app.pipeline.stages.normalizer import NormalizerStage
from app.pipeline.stages.parser import ParserStage


def run_pipeline_for_job(job_id_str: str) -> dict:
    session_factory = get_session_factory()
    db = session_factory()
    job_id = uuid.UUID(job_id_str)

    try:
        job = db.get(AnalysisJob, job_id)
        if not job:
            return {"error": f"Job {job_id_str} not found"}

        print(f"[PipelineRunner] Starting job {job.id} for journal {job.journal.title}")
        job.status = JobStatus.RUNNING
        job.started_at = datetime.now(UTC)
        job.current_step = "HARVESTER"
        job.progress = 10.0
        db.commit()

        # 1. HARVESTER
        print("[PipelineRunner] Stage 1: Harvesting metadata...")
        h_count = HarvesterStage.run(db, job)
        db.refresh(job)
        if job.status == JobStatus.CANCELLED:
            print(f"[PipelineRunner] Job {job.id} was cancelled after Harvester stage.")
            return {"job_id": job_id_str, "status": "CANCELLED"}
        job.current_step = "FETCHER"
        job.progress = 30.0
        db.commit()
        print(f"[PipelineRunner] Harvested {h_count} articles.")

        # 2. FETCHER
        print("[PipelineRunner] Stage 2: Fetching full-text PDFs/XMLs...")
        f_count = FetcherStage.run(db, job)
        db.refresh(job)
        if job.status == JobStatus.CANCELLED:
            print(f"[PipelineRunner] Job {job.id} was cancelled after Fetcher stage.")
            return {"job_id": job_id_str, "status": "CANCELLED"}
        job.current_step = "PARSER"
        job.progress = 60.0
        db.commit()
        print(f"[PipelineRunner] Fetched {f_count} files into MinIO.")

        # 3. PARSER
        print("[PipelineRunner] Stage 3: Parsing XML / GROBID TEI-XML...")
        p_count = ParserStage.run(db, job)
        db.refresh(job)
        if job.status == JobStatus.CANCELLED:
            print(f"[PipelineRunner] Job {job.id} was cancelled after Parser stage.")
            return {"job_id": job_id_str, "status": "CANCELLED"}
        job.current_step = "NORMALIZER"
        job.progress = 85.0
        db.commit()
        print(f"[PipelineRunner] Parsed {p_count} articles.")

        # 4. NORMALIZER
        print("[PipelineRunner] Stage 4: Normalizing into NormalizedArticle schema...")
        n_count = NormalizerStage.run(db, job)
        db.refresh(job)
        if job.status == JobStatus.CANCELLED:
            print(f"[PipelineRunner] Job {job.id} was cancelled after Normalizer stage.")
            return {"job_id": job_id_str, "status": "CANCELLED"}
        job.current_step = "COMPLETED"
        job.status = JobStatus.COMPLETED
        job.progress = 100.0
        job.completed_at = datetime.now(UTC)
        db.commit()
        print(f"[PipelineRunner] Completed! {n_count} NormalizedArticles ready for Member 3.")
        # 5. AUTO CLEANUP RAW FILES (Zero-Disk Footprint)
        if settings.AUTO_CLEANUP_RAW_FILES:
            from app.pipeline.storage import storage_service

            prefix = settings.MINIO_PREFIX
            cleaned = storage_service.delete_prefix(f"{prefix}/{job.journal_id}/")
            print(
                f"[PipelineRunner] Stage 5: Zero-disk cleanup completed ({cleaned} raw files removed from MinIO)."
            )

        return {
            "job_id": job_id_str,
            "status": "COMPLETED",
            "harvested": h_count,
            "fetched": f_count,
            "parsed": p_count,
            "normalized": n_count,
        }

    except Exception as e:
        print(f"[PipelineRunner] Error running pipeline: {e}")
        db.rollback()
        job = db.get(AnalysisJob, job_id)
        if job and job.status != JobStatus.CANCELLED:
            job.status = JobStatus.FAILED
            job.error_message = str(e)
            job.completed_at = datetime.now(UTC)
            db.commit()
        raise e
    finally:
        db.close()

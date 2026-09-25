import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.config import settings
from app.core.database import get_session_factory
from app.modules.journals.models import AnalysisJob, ArticleStatus, JobArticle, JobStatus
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
        job.progress = 5.0
        db.commit()

        # 1. HARVESTER
        print("[PipelineRunner] Stage 1: Harvesting metadata...")
        h_count = HarvesterStage.run(db, job)
        db.refresh(job)
        if job.status == JobStatus.CANCELLED:
            print(f"[PipelineRunner] Job {job.id} was cancelled after Harvester stage.")
            return {"job_id": job_id_str, "status": "CANCELLED"}
        job.progress = 10.0
        db.commit()
        print(f"[PipelineRunner] Harvested {h_count} articles.")

        # Chunking:
        # Load harvested articles
        stmt = (
            select(JobArticle)
            .where(JobArticle.job_id == job.id, JobArticle.status == ArticleStatus.HARVESTED)
            .order_by(JobArticle.created_at.asc())
        )
        harvested_articles = list(db.scalars(stmt).all())
        total_articles = len(harvested_articles)

        chunk_size = getattr(settings, "PIPELINE_CHUNK_SIZE", 30)
        concurrency = getattr(settings, "PIPELINE_CONCURRENCY", 5)

        total_fetched = 0
        total_parsed = 0
        total_normalized = 0

        if total_articles == 0:
            chunks = []
        else:
            chunks = [
                harvested_articles[i : i + chunk_size] for i in range(0, total_articles, chunk_size)
            ]

        total_chunks = len(chunks)
        print(
            f"[PipelineRunner] Processing {total_articles} articles across {total_chunks} chunks "
            f"(chunk_size={chunk_size}, concurrency={concurrency})..."
        )

        for chunk_idx, chunk in enumerate(chunks):
            db.refresh(job)
            if job.status == JobStatus.CANCELLED:
                print(f"[PipelineRunner] Job {job.id} was cancelled before chunk {chunk_idx + 1}.")
                return {"job_id": job_id_str, "status": "CANCELLED"}

            current_chunk_num = chunk_idx + 1
            print(
                f"[PipelineRunner] --- Processing Chunk {current_chunk_num}/{total_chunks} "
                f"({len(chunk)} articles) ---"
            )

            # 2. FETCHER for this chunk
            job.current_step = f"FETCHING_CHUNK_{current_chunk_num}/{total_chunks}"
            db.commit()
            f_count = FetcherStage.run(db, job, articles=chunk, max_workers=concurrency)
            total_fetched += f_count

            db.refresh(job)
            if job.status == JobStatus.CANCELLED:
                print(
                    f"[PipelineRunner] Job {job.id} was cancelled after Fetcher in chunk {current_chunk_num}."
                )
                return {"job_id": job_id_str, "status": "CANCELLED"}

            # 3. PARSER for this chunk
            job.current_step = f"PARSING_CHUNK_{current_chunk_num}/{total_chunks}"
            db.commit()
            p_count = ParserStage.run(db, job, articles=chunk)
            total_parsed += p_count

            db.refresh(job)
            if job.status == JobStatus.CANCELLED:
                print(
                    f"[PipelineRunner] Job {job.id} was cancelled after Parser in chunk {current_chunk_num}."
                )
                return {"job_id": job_id_str, "status": "CANCELLED"}

            # 4. NORMALIZER for this chunk
            job.current_step = f"NORMALIZING_CHUNK_{current_chunk_num}/{total_chunks}"
            db.commit()
            n_count = NormalizerStage.run(db, job, articles=chunk)
            total_normalized += n_count

            db.refresh(job)
            if job.status == JobStatus.CANCELLED:
                print(
                    f"[PipelineRunner] Job {job.id} was cancelled after Normalizer in chunk {current_chunk_num}."
                )
                return {"job_id": job_id_str, "status": "CANCELLED"}

            # Incremental progress: 10% to 90%
            chunk_progress = 10.0 + (float(current_chunk_num) / float(total_chunks)) * 80.0
            job.progress = round(chunk_progress, 1)
            db.commit()
            print(
                f"[PipelineRunner] Chunk {current_chunk_num}/{total_chunks} committed. Progress: {job.progress}%."
            )

        # 5. AUTO CLEANUP RAW FILES (Zero-Disk Footprint)
        if settings.AUTO_CLEANUP_RAW_FILES:
            from app.pipeline.storage import storage_service

            prefix = settings.MINIO_PREFIX
            cleaned = storage_service.delete_prefix(f"{prefix}/{job.journal_id}/")
            print(
                f"[PipelineRunner] Zero-disk cleanup completed ({cleaned} raw files removed from MinIO)."
            )

        job.current_step = "COMPLETED"
        job.status = JobStatus.COMPLETED
        job.progress = 100.0
        job.completed_at = datetime.now(UTC)
        db.commit()
        print(
            f"[PipelineRunner] Completed! {total_normalized} NormalizedArticles ready for Member 3."
        )

        return {
            "job_id": job_id_str,
            "status": "COMPLETED",
            "harvested": h_count,
            "fetched": total_fetched,
            "parsed": total_parsed,
            "normalized": total_normalized,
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

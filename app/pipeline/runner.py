import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.config import settings
from app.core.database import get_session_factory
from app.modules.journals.models import AnalysisJob, ArticleStatus, JobArticle, JobStatus
from app.pipeline.lease import PipelineLeaseLostError, assert_lease
from app.pipeline.stages.fetcher import FetcherStage
from app.pipeline.stages.harvester import HarvesterStage
from app.pipeline.stages.normalizer import NormalizerStage
from app.pipeline.stages.parser import ParserStage


def _optional_lease_kwargs(lease_check: Callable[[], bool] | None) -> dict:
    return {"lease_check": lease_check} if lease_check is not None else {}


def run_pipeline_for_job(job_id_str: str, lease_check: Callable[[], bool] | None = None) -> dict:
    session_factory = get_session_factory()
    db = session_factory()
    job_id = uuid.UUID(job_id_str)

    try:
        job = db.get(AnalysisJob, job_id)
        if not job:
            return {"error": f"Job {job_id_str} not found"}

        assert_lease(lease_check)
        print(f"[PipelineRunner] Starting job {job.id} for journal {job.journal.title}")
        job.status = JobStatus.RUNNING
        job.started_at = datetime.now(UTC)
        job.current_step = "HARVESTER"
        job.progress = 5.0
        db.commit()

        # 1. HARVESTER: Harvest initial batch
        print("[PipelineRunner] Stage 1: Harvesting metadata...")
        h_count = HarvesterStage.run(db, job, **_optional_lease_kwargs(lease_check))
        db.refresh(job)
        if job.status == JobStatus.CANCELLED:
            print(f"[PipelineRunner] Job {job.id} was cancelled after Harvester stage.")
            return {"job_id": job_id_str, "status": "CANCELLED"}
        job.progress = 10.0
        assert_lease(lease_check)
        db.commit()
        print(f"[PipelineRunner] Harvested initial {h_count} articles.")

        # Determine target articles
        stmt_existing = select(JobArticle.doi).where(JobArticle.job_id == job.id)
        seen_dois = set(db.scalars(stmt_existing).all())
        total_harvested = max(h_count, len(seen_dois))

        if job.configuration and getattr(job.configuration, "target_articles", None):
            target_count = job.configuration.target_articles
        else:
            target_count = total_harvested if total_harvested > 0 else 300

        chunk_size = getattr(settings, "PIPELINE_CHUNK_SIZE", 30)
        concurrency = getattr(settings, "PIPELINE_CONCURRENCY", 5)

        # Calculate max budget: allow at least 2x target_count or additional attempts
        max_budget = max(target_count * 2, total_harvested + target_count)

        total_fetched = 0
        total_parsed = 0
        total_normalized = 0
        clean_count = 0
        openalex_page = 1 + (total_harvested // 100)
        is_exhausted = False
        batch_num = 0

        print(
            f"[PipelineRunner] Adaptive Replenishment: Target = {target_count} clean articles "
            f"(chunk_size={chunk_size}, concurrency={concurrency}, max_budget={max_budget}, total_in_db={total_harvested})..."
        )

        # Initial unprocessed queue from DB
        stmt_initial = (
            select(JobArticle)
            .where(JobArticle.job_id == job.id, JobArticle.status == ArticleStatus.HARVESTED)
            .order_by(JobArticle.created_at.asc())
        )
        harvest_queue = list(db.scalars(stmt_initial).all())

        while clean_count < target_count:
            db.refresh(job)
            assert_lease(lease_check)
            if job.status == JobStatus.CANCELLED:
                print(f"[PipelineRunner] Job {job.id} was cancelled.")
                return {"job_id": job_id_str, "status": "CANCELLED"}

            needed = min(chunk_size, target_count - clean_count)

            # Pull up to `needed` from existing queue
            batch = []
            if harvest_queue:
                batch = harvest_queue[:needed]
                harvest_queue = harvest_queue[needed:]

            # If queue is empty / short, and budget allows, harvest substitute slice from OpenAlex
            if len(batch) < needed and not is_exhausted and total_harvested < max_budget:
                harvest_needed = needed - len(batch)
                new_articles, seen_dois, openalex_page, is_exhausted = HarvesterStage.harvest_batch(
                    db=db,
                    job=job,
                    needed=harvest_needed,
                    seen_dois=seen_dois,
                    start_page=openalex_page,
                    **_optional_lease_kwargs(lease_check),
                )
                batch.extend(new_articles)
                total_harvested += len(new_articles)

            if not batch:
                print(
                    f"[PipelineRunner] No more articles available for job {job.id} "
                    f"(exhausted={is_exhausted}, total_harvested={total_harvested}, clean={clean_count}/{target_count})."
                )
                break

            batch_num += 1
            print(
                f"[PipelineRunner] --- Batch {batch_num}: Processing {len(batch)} articles "
                f"(Clean: {clean_count}/{target_count}) ---"
            )

            # 2. FETCHER for this batch
            job.current_step = f"FETCHING_BATCH_{batch_num} ({clean_count}/{target_count} clean)"
            assert_lease(lease_check)
            db.commit()
            f_count = FetcherStage.run(
                db,
                job,
                articles=batch,
                max_workers=concurrency,
                **_optional_lease_kwargs(lease_check),
            )
            total_fetched += f_count

            db.refresh(job)
            if job.status == JobStatus.CANCELLED:
                print(
                    f"[PipelineRunner] Job {job.id} cancelled after Fetcher in batch {batch_num}."
                )
                return {"job_id": job_id_str, "status": "CANCELLED"}

            # 3. PARSER for this batch
            job.current_step = f"PARSING_BATCH_{batch_num} ({clean_count}/{target_count} clean)"
            assert_lease(lease_check)
            db.commit()
            p_count = ParserStage.run(
                db, job, articles=batch, **_optional_lease_kwargs(lease_check)
            )
            total_parsed += p_count

            db.refresh(job)
            if job.status == JobStatus.CANCELLED:
                print(f"[PipelineRunner] Job {job.id} cancelled after Parser in batch {batch_num}.")
                return {"job_id": job_id_str, "status": "CANCELLED"}

            # 4. NORMALIZER for this batch
            job.current_step = f"NORMALIZING_BATCH_{batch_num} ({clean_count}/{target_count} clean)"
            assert_lease(lease_check)
            db.commit()
            n_count = NormalizerStage.run(
                db, job, articles=batch, **_optional_lease_kwargs(lease_check)
            )
            total_normalized += n_count
            clean_count += n_count

            db.refresh(job)
            if job.status == JobStatus.CANCELLED:
                print(
                    f"[PipelineRunner] Job {job.id} cancelled after Normalizer in batch {batch_num}."
                )
                return {"job_id": job_id_str, "status": "CANCELLED"}

            # If batch produced zero clean articles, log and continue replenishing
            if n_count == 0:
                print(
                    f"[PipelineRunner] Batch {batch_num}: 0/{len(batch)} clean articles. "
                    f"Continuing to replenish from OpenAlex (Total clean: {clean_count}/{target_count})..."
                )

            # Incremental progress: 10% to 95%
            chunk_progress = 10.0 + min(85.0, (float(clean_count) / float(target_count)) * 85.0)
            job.progress = round(chunk_progress, 1)
            assert_lease(lease_check)
            db.commit()
            print(
                f"[PipelineRunner] Batch {batch_num} committed. "
                f"Clean: {clean_count}/{target_count} ({job.progress}%)."
            )

        # 5. AUTO CLEANUP RAW FILES (Zero-Disk Footprint)
        profile = getattr(settings, "RUNTIME_PROFILE", "server")
        profile = getattr(profile, "value", profile)
        if str(profile).lower() != "desktop" and settings.AUTO_CLEANUP_RAW_FILES:
            from app.pipeline.storage import storage_service

            prefix = settings.MINIO_PREFIX
            cleaned = storage_service.delete_prefix(f"{prefix}/{job.journal_id}/")
            print(
                f"[PipelineRunner] Zero-disk cleanup completed ({cleaned} raw files removed from MinIO)."
            )

        job.completed_at = datetime.now(UTC)
        if clean_count >= target_count:
            job.current_step = "COMPLETED"
            job.status = JobStatus.COMPLETED
            job.progress = 100.0
            print(
                f"[PipelineRunner] Completed! {clean_count}/{target_count} NormalizedArticles ready."
            )
        elif clean_count > 0:
            reason = "Cạn nguồn bài khả dụng" if is_exhausted else "Chạm hạn mức thử tối đa"
            job.current_step = "COMPLETED"
            job.status = JobStatus.COMPLETED
            job.progress = 100.0
            job.error_message = (
                f"{reason}: Thu thập và chuẩn hóa thành công {clean_count}/{target_count} bài."
            )
            print(f"[PipelineRunner] Completed with warning: {job.error_message}")
        else:
            reason = (
                "Cạn nguồn bài khả dụng" if is_exhausted else f"Đã thử tối đa {total_harvested} bài"
            )
            job.current_step = "FAILED"
            job.status = JobStatus.FAILED
            job.progress = 0.0
            job.error_message = f"{reason} nhưng không thu được bài hợp lệ nào (do tường lửa nhà xuất bản/bot challenge)."
            print(f"[PipelineRunner] Failed: {job.error_message}")

        assert_lease(lease_check)
        db.commit()

        return {
            "job_id": job_id_str,
            # Preserve the existing worker-facing return contract. Queue
            # adapters inspect the persisted AnalysisJob status for terminal
            # success/failure, rather than trusting this legacy field.
            "status": "COMPLETED",
            "harvested": total_harvested,
            "fetched": total_fetched,
            "parsed": total_parsed,
            "normalized": total_normalized,
        }

    except PipelineLeaseLostError:
        db.rollback()
        raise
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

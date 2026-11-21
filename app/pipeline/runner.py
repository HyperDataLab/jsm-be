from datetime import UTC, datetime
from typing import Any

from app.core.config import settings
from app.core.offline import ensure_openalex_available
from app.db.repositories.base import FirestoreDocument
from app.db.repositories.job_article_repo import job_article_repo
from app.db.repositories.job_repo import job_repo
from app.db.repositories.journal_config_repo import journal_config_repo
from app.db.repositories.journal_repo import journal_repo
from app.modules.journals.models import ArticleStatus, JobStatus
from app.pipeline.stages.fetcher import FetcherStage
from app.pipeline.stages.harvester import HarvesterStage
from app.pipeline.stages.normalizer import NormalizerStage
from app.pipeline.stages.parser import ParserStage


def run_pipeline_for_job(job_id_str: str) -> dict:
    job_id_str = str(job_id_str)
    job = job_repo.get(job_id_str)

    if not job:
        return {"error": f"Job {job_id_str} not found"}

    try:
        journal = journal_repo.get(str(job.journal_id))
        config = journal_config_repo.get(str(job.configuration_id))

        def refresh_job() -> FirestoreDocument:
            j = job_repo.get(job_id_str)
            if not j:
                raise ValueError(f"Job {job_id_str} not found in DB")
            j.journal = journal
            j.configuration = config
            return j

        # Attach to job for convenience in stages
        job = refresh_job()

        print(
            f"[PipelineRunner] Starting job {job.id} for journal {journal.title if journal else 'Unknown'}"
        )

        job_repo.update(
            job_id_str,
            {
                "status": JobStatus.RUNNING,
                "started_at": datetime.now(UTC).isoformat(),
                "current_step": "HARVESTER",
                "progress": 0.0,
            },
        )
        job = refresh_job()

        # Resume from persisted article states. A retry must count articles already
        # normalized rather than restarting the successful-paper count at zero.
        if job.configuration and job.configuration.get("target_articles"):
            target_count = job.configuration.get("target_articles")
        else:
            target_count = 300

        existing_articles = job_article_repo.list_by_job(job_id_str)
        clean_count = sum(
            1
            for article in existing_articles
            if (article.get("status") if hasattr(article, "get") else article.status)
            == ArticleStatus.NORMALIZED
        )
        seen_dois = job_article_repo.get_seen_dois(job_id_str)
        total_harvested = len(seen_dois)

        chunk_size = getattr(settings, "PIPELINE_CHUNK_SIZE", 30)
        concurrency = getattr(settings, "PIPELINE_CONCURRENCY", 5)

        total_fetched = 0
        total_parsed = 0
        total_normalized = clean_count
        openalex_page = 1
        openalex_cursor: str | None = None
        is_exhausted = False
        batch_num = 0

        print(
            f"[PipelineRunner] Adaptive Replenishment: Target = {target_count} clean articles "
            f"(chunk_size={chunk_size}, concurrency={concurrency}, total_in_db={total_harvested})..."
        )

        # Initial unprocessed queue from DB
        harvest_queue = job_article_repo.list_by_job(job_id_str, status=ArticleStatus.HARVESTED)
        harvest_queue.sort(key=lambda x: str(x.get("created_at", "")))

        while clean_count < target_count:
            job = refresh_job()

            if job.status == JobStatus.CANCELLED:
                print(f"[PipelineRunner] Job {job.id} was cancelled.")
                return {"job_id": job_id_str, "status": "CANCELLED"}

            needed = min(chunk_size, target_count - clean_count)

            # Pull up to `needed` from existing queue
            batch: list[Any] = []
            if harvest_queue:
                batch = list(harvest_queue[:needed])
                harvest_queue = harvest_queue[needed:]

            # Continue harvesting candidates until the success target is met or the
            # source has no more pages. Failed works are replaced by fresh candidates.
            if len(batch) < needed and not is_exhausted:
                ensure_openalex_available()
                harvest_needed = needed - len(batch)
                previously_seen = len(seen_dois)
                (
                    new_articles,
                    seen_dois,
                    openalex_page,
                    openalex_cursor,
                    is_exhausted,
                ) = HarvesterStage.harvest_batch(
                    job=job,
                    needed=harvest_needed,
                    seen_dois=seen_dois,
                    start_page=openalex_page,
                    start_cursor=openalex_cursor,
                )
                batch.extend(new_articles)
                total_harvested += max(0, len(seen_dois) - previously_seen)

                # Keep candidates beyond this processing chunk for subsequent batches.
                if len(batch) > needed:
                    harvest_queue.extend(batch[needed:])
                    batch = batch[:needed]

            job = refresh_job()
            if job.status == JobStatus.CANCELLED:
                print(f"[PipelineRunner] Job {job.id} was cancelled while harvesting.")
                return {"job_id": job_id_str, "status": "CANCELLED"}

            if not batch:
                page_limit_reached = (
                    not settings.OPENALEX_API_KEY
                    and openalex_page > HarvesterStage.MAX_PAGE_LIMIT
                )
                stop_reason = (
                    "OpenAlex page limit reached (10,000 works)"
                    if page_limit_reached
                    else "OpenAlex returned no more matching works"
                    if is_exhausted
                    else "OpenAlex returned no new candidate works"
                )
                print(
                    f"[PipelineRunner] No more articles available for job {job.id} "
                    f"(reason={stop_reason}, total_harvested={total_harvested}, clean={clean_count}/{target_count})."
                )
                break

            batch_num += 1
            print(
                f"[PipelineRunner] --- Batch {batch_num}: Processing {len(batch)} articles "
                f"(Clean: {clean_count}/{target_count}) ---"
            )

            # 2. FETCHER for this batch
            job_repo.update(
                job_id_str,
                {
                    "current_step": f"FETCHING_BATCH_{batch_num} ({clean_count}/{target_count} clean)"
                },
            )
            job = refresh_job()
            ensure_openalex_available()
            f_count = FetcherStage.run(job, articles=batch, max_workers=concurrency)
            total_fetched += f_count

            job = refresh_job()
            if job.status == JobStatus.CANCELLED:
                print(
                    f"[PipelineRunner] Job {job.id} cancelled after Fetcher in batch {batch_num}."
                )
                return {"job_id": job_id_str, "status": "CANCELLED"}

            # 3. PARSER for this batch
            job_repo.update(
                job_id_str,
                {"current_step": f"PARSING_BATCH_{batch_num} ({clean_count}/{target_count} clean)"},
            )
            job = refresh_job()

            p_count = ParserStage.run(job, articles=batch, max_workers=concurrency)
            total_parsed += p_count

            job = refresh_job()
            if job.status == JobStatus.CANCELLED:
                print(f"[PipelineRunner] Job {job.id} cancelled after Parser in batch {batch_num}.")
                return {"job_id": job_id_str, "status": "CANCELLED"}

            # 4. NORMALIZER for this batch
            job_repo.update(
                job_id_str,
                {
                    "current_step": f"NORMALIZING_BATCH_{batch_num} ({clean_count}/{target_count} clean)"
                },
            )
            job = refresh_job()

            n_count = NormalizerStage.run(job, articles=batch, max_workers=concurrency)
            total_normalized += n_count
            clean_count += n_count

            job = refresh_job()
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

            # Progress reflects valid normalized papers against the requested target.
            chunk_progress = min(99.0, (float(clean_count) / float(target_count)) * 100.0)
            job_repo.update(job_id_str, {"progress": round(chunk_progress, 1)})
            job = refresh_job()

            print(
                f"[PipelineRunner] Batch {batch_num} committed. "
                f"Clean: {clean_count}/{target_count} ({job.progress}%)."
            )

        # 5. AUTO CLEANUP RAW FILES (Zero-Disk Footprint)
        if settings.AUTO_CLEANUP_RAW_FILES:
            from app.pipeline.storage import storage_service

            prefix = settings.STORAGE_PREFIX
            cleaned = storage_service.delete_prefix(f"{prefix}/{job.journal_id}/")
            print(
                f"[PipelineRunner] Zero-disk cleanup completed ({cleaned} raw files removed from storage)."
            )

        final_update: dict[str, Any] = {"completed_at": datetime.now(UTC).isoformat()}

        if clean_count >= target_count:
            final_update["current_step"] = "COMPLETED"
            final_update["status"] = JobStatus.COMPLETED
            final_update["progress"] = 100.0
            print(
                f"[PipelineRunner] Completed! {clean_count}/{target_count} NormalizedArticles ready."
            )
        else:
            if not settings.OPENALEX_API_KEY and openalex_page > HarvesterStage.MAX_PAGE_LIMIT:
                reason = "Đã chạm giới hạn 10.000 kết quả OpenAlex; cần API key để tiếp tục phân trang."
            elif is_exhausted:
                reason = "OpenAlex không còn bài khớp bộ lọc."
            else:
                reason = "Không tìm thấy thêm bài ứng viên mới từ OpenAlex."
            final_update["current_step"] = "FAILED"
            final_update["status"] = JobStatus.FAILED
            final_update["progress"] = round((clean_count / target_count) * 100, 1)
            final_update["error_message"] = (
                f"{reason} Đã chuẩn hóa {clean_count}/{target_count} bài hợp lệ."
            )
            print(f"[PipelineRunner] Failed: {final_update['error_message']}")

        job_repo.update(job_id_str, final_update)

        return {
            "job_id": job_id_str,
            "status": str(final_update["status"]),
            "harvested": total_harvested,
            "fetched": total_fetched,
            "parsed": total_parsed,
            "normalized": total_normalized,
        }

    except Exception as e:
        print(f"[PipelineRunner] Error running pipeline: {e}")
        try:
            job = job_repo.get(job_id_str)
            if job and job.status != JobStatus.CANCELLED:
                job_repo.update(
                    job_id_str,
                    {
                        "status": JobStatus.FAILED,
                        "error_message": str(e),
                        "completed_at": datetime.now(UTC).isoformat(),
                    },
                )
        except Exception:
            pass
        raise e

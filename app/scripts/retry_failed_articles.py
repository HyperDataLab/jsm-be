"""
Retry and Recovery Script for FAILED Articles

Iterates over all articles currently marked FAILED, resets them to HARVESTED,
and runs the enhanced Fetcher -> Parser -> Normalizer pipeline with:
- Springer Nature bot interstitial page bypass
- Throttled Europe PMC REST API (0.3s sleep) with retry
- Automatic normalization and MinIO XML persistence
"""

import time

from sqlalchemy import func, select

from app.core.database import get_session_factory
from app.modules.journals.models import (
    AnalysisJob,
    ArticleStatus,
    JobArticle,
    JobStatus,
)
from app.pipeline.stages.fetcher import FetcherStage
from app.pipeline.stages.normalizer import NormalizerStage
from app.pipeline.stages.parser import ParserStage
from app.pipeline.storage import storage_service


def run_recovery():
    print("=" * 80)
    print("  JSM ARTICLES RETRY & RECOVERY RUNNER")
    print("  Bypassing Bot Interstitials & Europe PMC Rate Limits")
    print("=" * 80)

    db_factory = get_session_factory()
    with db_factory() as db:
        failed_articles = list(
            db.scalars(select(JobArticle).where(JobArticle.status == ArticleStatus.FAILED)).all()
        )
        total_failed = len(failed_articles)
        print(f"[*] Found {total_failed} articles currently in FAILED status.")

        if total_failed == 0:
            print("[✓] No failed articles to retry. Everything is in order!")
            return

        # Reset all failed to HARVESTED
        for a in failed_articles:
            a.status = ArticleStatus.HARVESTED
            a.error_message = None
            a.retry_count += 1
        db.commit()
        print(f"[+] Reset {total_failed} articles back to HARVESTED status.")

        # Group by job_id to run stages per job
        job_ids = list({a.job_id for a in failed_articles})
        print(f"[*] Grouped into {len(job_ids)} distinct AnalysisJobs.")

    overall_recovered = 0
    start_time = time.time()

    for idx, j_id in enumerate(job_ids, 1):
        with db_factory() as db:
            job = db.get(AnalysisJob, j_id)
            if not job:
                continue

            print(f"\n[{idx}/{len(job_ids)}] >>> Retrying Job: {job.id} ({job.journal.title})")

            # 1. Re-run Fetcher on HARVESTED articles
            job.current_step = "FETCHER_RETRY"
            db.commit()
            print("  Stage 2: Fetching full-text with bot-bypass...")
            f_count = FetcherStage.run(db, job)
            print(f"  [✓] Fetched {f_count} newly recovered files into MinIO.")

            # 2. Re-run Parser on newly FETCHED articles
            job.current_step = "PARSER_RETRY"
            db.commit()
            print("  Stage 3: Parsing XML structure...")
            p_count = ParserStage.run(db, job)
            print(f"  [✓] Parsed {p_count} articles.")

            # 3. Re-run Normalizer on newly PARSED articles
            job.current_step = "NORMALIZER_RETRY"
            db.commit()
            print("  Stage 4: Normalizing articles...")
            n_count = NormalizerStage.run(db, job)
            print(f"  [✓] Normalized {n_count} articles.")

            overall_recovered += n_count

            # Update job progress & completed status
            total_norm_for_job = (
                db.scalar(
                    select(func.count(JobArticle.id)).where(
                        JobArticle.job_id == job.id,
                        JobArticle.status == ArticleStatus.NORMALIZED,
                    )
                )
                or 0
            )
            job.current_step = "COMPLETED"
            job.status = JobStatus.COMPLETED
            job.progress = 100.0
            db.commit()
            print(f"  [*] Total normalized articles now in job: {total_norm_for_job}")

    elapsed = time.time() - start_time
    print("\n" + "=" * 80)
    print("  RECOVERY RUN SUMMARY")
    print("=" * 80)
    print(f"  Total Attempted: {total_failed} articles")
    print(f"  Newly Recovered & Normalized: {overall_recovered} articles")
    print(f"  Recovery Rate: {(overall_recovered / total_failed * 100):.1f}%")
    print(f"  Time Elapsed: {elapsed:.1f}s ({elapsed / 60:.2f} mins)")

    # Final DB & MinIO Status
    with db_factory() as db:
        final_norm = (
            db.scalar(
                select(func.count(JobArticle.id)).where(
                    JobArticle.status == ArticleStatus.NORMALIZED
                )
            )
            or 0
        )
        final_failed = (
            db.scalar(
                select(func.count(JobArticle.id)).where(JobArticle.status == ArticleStatus.FAILED)
            )
            or 0
        )
        print("\n  [Final Database Status]")
        print(f"  Total NormalizedArticles: {final_norm}")
        print(f"  Remaining Failed: {final_failed}")

    if storage_service.use_minio:
        objs = list(
            storage_service.client.list_objects(
                storage_service.bucket, prefix="raw/", recursive=True
            )
        )
        mb = sum(o.size for o in objs) / (1024 * 1024)
        print(f"  Total Raw Objects in MinIO: {len(objs)} files ({mb:.2f} MB)")
    print("=" * 80)


if __name__ == "__main__":
    run_recovery()

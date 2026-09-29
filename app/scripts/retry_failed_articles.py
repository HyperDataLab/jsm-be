"""
Retry and Recovery Script for FAILED Articles

Iterates over all articles currently marked FAILED, resets them to HARVESTED,
and runs the enhanced Fetcher -> Parser -> Normalizer pipeline with:
- Springer Nature bot interstitial page bypass
- Throttled Europe PMC REST API (0.3s sleep) with retry
- Automatic normalization and MinIO XML persistence
"""

import time

from app.db.repositories.job_article_repo import job_article_repo
from app.db.repositories.job_repo import job_repo
from app.db.repositories.journal_repo import journal_repo
from app.modules.journals.models import ArticleStatus, JobStatus
from app.pipeline.stages.fetcher import FetcherStage
from app.pipeline.stages.normalizer import NormalizerStage
from app.pipeline.stages.parser import ParserStage
from app.pipeline.storage import storage_service


def run_recovery():
    print("=" * 80)
    print("  JSM ARTICLES RETRY & RECOVERY RUNNER")
    print("  Bypassing Bot Interstitials & Europe PMC Rate Limits (PostgreSQL)")
    print("=" * 80)

    # Find all articles currently in FAILED status
    all_failed = [
        doc
        for doc in job_article_repo.collection.stream()
        if doc.to_dict().get("status") == ArticleStatus.FAILED
    ]
    total_failed = len(all_failed)
    print(f"[*] Found {total_failed} articles currently in FAILED status.")

    if total_failed == 0:
        print("[✓] No failed articles to retry. Everything is in order!")
        return

    # Reset all failed to HARVESTED
    job_ids = set()
    for doc in all_failed:
        doc_data = doc.to_dict()
        art_id = doc.id
        j_id = doc_data.get("job_id")
        if j_id:
            job_ids.add(j_id)
        current_retries = doc_data.get("retry_count", 0)
        job_article_repo.update(
            art_id,
            {
                "status": ArticleStatus.HARVESTED,
                "error_message": None,
                "retry_count": current_retries + 1,
            },
        )

    print(f"[+] Reset {total_failed} articles back to HARVESTED status.")
    print(f"[*] Grouped into {len(job_ids)} distinct AnalysisJobs.")

    overall_recovered = 0
    start_time = time.time()

    for idx, j_id in enumerate(job_ids, 1):
        job = job_repo.get(str(j_id))
        if not job:
            continue

        journal = journal_repo.get(str(job.journal_id))
        job.journal = journal

        print(
            f"\n[{idx}/{len(job_ids)}] >>> Retrying Job: {job.id} ({journal.title if journal else 'Unknown'})"
        )

        # 1. Re-run Fetcher on HARVESTED articles
        job_repo.update(str(job.id), {"current_step": "FETCHER_RETRY"})
        print("  Stage 2: Fetching full-text with bot-bypass...")
        f_count = FetcherStage.run(job)
        print(f"  [✓] Fetched {f_count} newly recovered files into storage.")

        # 2. Re-run Parser on newly FETCHED articles
        job_repo.update(str(job.id), {"current_step": "PARSER_RETRY"})
        print("  Stage 3: Parsing XML structure...")
        p_count = ParserStage.run(job)
        print(f"  [✓] Parsed {p_count} articles.")

        # 3. Re-run Normalizer on newly PARSED articles
        job_repo.update(str(job.id), {"current_step": "NORMALIZER_RETRY"})
        print("  Stage 4: Normalizing articles...")
        n_count = NormalizerStage.run(job)
        print(f"  [✓] Normalized {n_count} articles.")

        overall_recovered += n_count

        # Update job progress & completed status
        total_norm_for_job = job_article_repo.count_by_job_and_status(
            str(job.id), ArticleStatus.NORMALIZED
        )
        job_repo.update(
            str(job.id),
            {
                "current_step": "COMPLETED",
                "status": JobStatus.COMPLETED,
                "progress": 100.0,
            },
        )
        print(f"  [*] Total normalized articles now in job: {total_norm_for_job}")

    elapsed = time.time() - start_time
    print("\n" + "=" * 80)
    print("  RECOVERY RUN SUMMARY")
    print("=" * 80)
    print(f"  Total Attempted: {total_failed} articles")
    print(f"  Newly Recovered & Normalized: {overall_recovered} articles")
    print(f"  Recovery Rate: {(overall_recovered / total_failed * 100):.1f}%")
    print(f"  Time Elapsed: {elapsed:.1f}s ({elapsed / 60:.2f} mins)")

    try:
        count, mb = storage_service.get_stats(prefix="raw/")
        provider = "Cloudinary" if storage_service.use_cloudinary else "Local Disk"
        print(f"  Total Raw Objects ({provider}): {count} files ({mb:.2f} MB)")
    except Exception as e:
        print(f"  [!] Storage status check error: {e}")
    print("=" * 80)


if __name__ == "__main__":
    run_recovery()

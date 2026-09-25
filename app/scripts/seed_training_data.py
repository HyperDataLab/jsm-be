"""
Automated Training Dataset Seeder for Member 3 (NLP / Style Miner)

Seeds ~900 pure Open Access research articles across 5 gold OA journals:
1. PLOS ONE (Multidisciplinary Science & Engineering)
2. PeerJ Computer Science (Computer Science & AI)
3. BMC Bioinformatics (Bioinformatics & Computational Biology)
4. Frontiers in Artificial Intelligence (AI & Data Science)
5. Scientific Reports (Multidisciplinary & Natural Sciences)

Execution flow:
- Queries/verifies OpenAlex metadata for each journal
- Synchronizes local Journal & JournalConfiguration (target_articles=180, 2022-2024)
- Creates AnalysisJob and executes 4-stage pipeline:
  Harvester -> Fetcher -> Parser -> Normalizer
- Retains all raw XML/PDF files permanently in MinIO (AUTO_CLEANUP_RAW_FILES=False)
- Verifies normalized article count in PostgreSQL and raw files in MinIO
"""

import argparse
import time
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_session_factory
from app.modules.journals.models import (
    AnalysisJob,
    ArticleStatus,
    JobArticle,
    JobStatus,
    Journal,
    JournalConfiguration,
)
from app.pipeline.runner import run_pipeline_for_job
from app.pipeline.storage import storage_service

OA_JOURNALS_CATALOG = [
    {
        "key": "plos_one",
        "title": "PLOS ONE",
        "openalex_id": "https://openalex.org/S202381698",
        "issn_l": "1932-6203",
        "issns": ["1932-6203"],
        "publisher": "Public Library of Science",
        "homepage_url": "https://journals.plos.org/plosone/",
        "domain": "Multidisciplinary Science & Engineering",
        "target_articles": 180,
    },
    {
        "key": "peerj_cs",
        "title": "PeerJ Computer Science",
        "openalex_id": "https://openalex.org/S4210178049",
        "issn_l": "2376-5992",
        "issns": ["2376-5992"],
        "publisher": "PeerJ",
        "homepage_url": "https://peerj.com/computer-science/",
        "domain": "Computer Science & Artificial Intelligence",
        "target_articles": 180,
    },
    {
        "key": "bmc_bioinformatics",
        "title": "BMC Bioinformatics",
        "openalex_id": "https://openalex.org/S19032547",
        "issn_l": "1471-2105",
        "issns": ["1471-2105"],
        "publisher": "BioMed Central",
        "homepage_url": "https://bmcbioinformatics.biomedcentral.com/",
        "domain": "Bioinformatics & Computational Biology",
        "target_articles": 180,
    },
    {
        "key": "frontiers_ai",
        "title": "Frontiers in Artificial Intelligence",
        "openalex_id": "https://openalex.org/S4210197006",
        "issn_l": "2624-8212",
        "issns": ["2624-8212"],
        "publisher": "Frontiers Media",
        "homepage_url": "https://www.frontiersin.org/journals/artificial-intelligence",
        "domain": "Artificial Intelligence & Data Science",
        "target_articles": 180,
    },
    {
        "key": "scientific_reports",
        "title": "Scientific Reports",
        "openalex_id": "https://openalex.org/S196734849",
        "issn_l": "2045-2322",
        "issns": ["2045-2322"],
        "publisher": "Nature Publishing Group",
        "homepage_url": "https://www.nature.com/srep/",
        "domain": "Multidisciplinary & Natural Sciences",
        "target_articles": 180,
    },
]


def ensure_journal_and_config(
    db: Session,
    meta: dict,
    target_articles: int,
    year_from: int,
    year_to: int,
) -> tuple[Journal, JournalConfiguration]:
    """Ensures journal and journal_configuration exist in DB, updating targets if needed."""
    stmt = select(Journal).where(
        (Journal.openalex_id == meta["openalex_id"]) | (Journal.issn_l == meta["issn_l"])
    )
    journal = db.scalar(stmt)

    if not journal:
        print(f"  [+] Creating new Journal record for: {meta['title']}")
        # Query OpenAlex to fill in live works_count & cited_by_count
        works_count = 0
        cited_by_count = 0
        try:
            with httpx.Client(timeout=10.0) as client:
                r = client.get(
                    f"https://api.openalex.org/sources/{meta['openalex_id']}",
                    headers={"User-Agent": f"JSM-Seeder/1.0 ({settings.OPENALEX_EMAIL})"},
                )
                if r.status_code == 200:
                    src_data = r.json()
                    works_count = src_data.get("works_count", 0)
                    cited_by_count = src_data.get("cited_by_count", 0)
        except Exception as e:
            print(f"  [!] OpenAlex source fetch warning: {e}")

        journal = Journal(
            openalex_id=meta["openalex_id"],
            title=meta["title"],
            issn_l=meta["issn_l"],
            issns=meta["issns"],
            publisher=meta["publisher"],
            homepage_url=meta["homepage_url"],
            works_count=works_count,
            cited_by_count=cited_by_count,
        )
        db.add(journal)
        db.commit()
        db.refresh(journal)
    else:
        print(f"  [*] Found existing Journal: {journal.title} (ID: {journal.id})")

    # Ensure Configuration exists
    stmt_cfg = select(JournalConfiguration).where(JournalConfiguration.journal_id == journal.id)
    config = db.scalar(stmt_cfg)

    if not config:
        print(
            f"  [+] Creating Configuration: target={target_articles}, years={year_from}-{year_to}"
        )
        config = JournalConfiguration(
            journal_id=journal.id,
            domain=meta["domain"],
            year_from=year_from,
            year_to=year_to,
            target_articles=target_articles,
            is_active=True,
        )
        db.add(config)
        db.commit()
        db.refresh(config)
    else:
        print(
            f"  [*] Updating Configuration: target={target_articles}, years={year_from}-{year_to}"
        )
        config.target_articles = target_articles
        config.year_from = year_from
        config.year_to = year_to
        config.domain = meta["domain"]
        config.is_active = True
        db.commit()
        db.refresh(config)

    return journal, config


def run_seeding(
    target_per_journal: int = 180,
    journal_filter: str | None = None,
    dry_run: bool = False,
    year_from: int = 2022,
    year_to: int = 2024,
    skip_if_completed: bool = False,
):
    print("=" * 80)
    print("  JSM RESEARCH DATASET SEEDER — 900 PURE OPEN ACCESS ARTICLES")
    print(f"  Timestamp: {datetime.now(UTC).isoformat()}")
    print(f"  Target per journal: {target_per_journal} articles")
    print(f"  Year range: {year_from} - {year_to}")
    print(f"  Dry run mode: {dry_run}")
    print(f"  MinIO auto-cleanup disabled: {not settings.AUTO_CLEANUP_RAW_FILES}")
    print(f"  GROBID URL: {settings.GROBID_URL}")
    print("=" * 80)

    # Filter catalog if requested
    catalog = OA_JOURNALS_CATALOG
    if journal_filter and journal_filter.lower() != "all":
        flt = journal_filter.lower()
        catalog = [
            j
            for j in catalog
            if flt in str(j.get("key", ""))
            or flt in str(j.get("title", "")).lower()
            or flt in str(j.get("issn_l", ""))
        ]
        if not catalog:
            print(
                f"[!] No journals matched filter '{journal_filter}'. Available: {[j['key'] for j in OA_JOURNALS_CATALOG]}"
            )
            return

    db_factory = get_session_factory()
    summary_results: list[dict[str, Any]] = []
    overall_start = time.time()

    for idx, meta in enumerate(catalog, 1):
        print(
            f"\n[{idx}/{len(catalog)}] >>> Processing Journal: {meta['title']} ({meta['domain']})"
        )
        with db_factory() as db:
            journal, config = ensure_journal_and_config(
                db=db,
                meta=meta,
                target_articles=target_per_journal,
                year_from=year_from,
                year_to=year_to,
            )

            # Check existing completed articles for this journal
            normalized_count = (
                db.scalar(
                    select(func.count(JobArticle.id)).where(
                        JobArticle.journal_id == journal.id,
                        JobArticle.status == ArticleStatus.NORMALIZED,
                    )
                )
                or 0
            )

            print(f"  [*] Current Normalized Articles in DB: {normalized_count}")

            if skip_if_completed and normalized_count >= target_per_journal:
                print(
                    f"  [✓] Journal already has {normalized_count} >= {target_per_journal} articles. Skipping."
                )
                summary_results.append(
                    {
                        "title": journal.title,
                        "job_id": "SKIPPED",
                        "status": "COMPLETED (CACHED)",
                        "harvested": "-",
                        "fetched": "-",
                        "parsed": "-",
                        "normalized": normalized_count,
                        "elapsed_sec": 0,
                    }
                )
                continue

            if dry_run:
                # Query OpenAlex works count to check availability
                clean_src = str(meta.get("openalex_id", "")).split("/")[-1]
                url = f"https://api.openalex.org/works?filter=primary_location.source.id:{clean_src},publication_year:{year_from}-{year_to},type:article&per-page=1"
                try:
                    with httpx.Client(timeout=10.0) as client:
                        resp = client.get(url)
                        available_works = resp.json().get("meta", {}).get("count", 0)
                except Exception:
                    available_works = "unknown"

                print(
                    f"  [DryRun] OpenAlex works available ({year_from}-{year_to}): {available_works}"
                )
                print(
                    f"  [DryRun] Would harvest {target_per_journal} articles and store in MinIO + PostgreSQL."
                )
                summary_results.append(
                    {
                        "title": journal.title,
                        "job_id": "DRY-RUN",
                        "status": "DRY-RUN",
                        "harvested": target_per_journal,
                        "fetched": target_per_journal,
                        "parsed": target_per_journal,
                        "normalized": target_per_journal,
                        "elapsed_sec": 0,
                    }
                )
                continue

            # Create new AnalysisJob
            job = AnalysisJob(
                journal_id=journal.id,
                configuration_id=config.id,
                status=JobStatus.PENDING,
                current_step="QUEUED",
                progress=0.0,
            )
            db.add(job)
            db.commit()
            db.refresh(job)
            job_id_str = str(job.id)
            print(f"  [+] Created AnalysisJob: {job_id_str}")

        # Run pipeline outside the session context so run_pipeline_for_job manages its own session
        print(f"  [*] Executing full pipeline for job {job_id_str}...")
        job_start = time.time()
        try:
            result = run_pipeline_for_job(job_id_str)
            job_elapsed = time.time() - job_start
            print(f"  [✓] Job {job_id_str} finished in {job_elapsed:.1f}s: {result}")
            summary_results.append(
                {
                    "title": meta["title"],
                    "job_id": job_id_str,
                    "status": result.get("status", "COMPLETED"),
                    "harvested": result.get("harvested", 0),
                    "fetched": result.get("fetched", 0),
                    "parsed": result.get("parsed", 0),
                    "normalized": result.get("normalized", 0),
                    "elapsed_sec": round(job_elapsed, 1),
                }
            )
        except Exception as e:
            job_elapsed = time.time() - job_start
            print(f"  [✗] Job {job_id_str} failed after {job_elapsed:.1f}s: {e}")
            summary_results.append(
                {
                    "title": meta["title"],
                    "job_id": job_id_str,
                    "status": f"FAILED: {e}",
                    "harvested": 0,
                    "fetched": 0,
                    "parsed": 0,
                    "normalized": 0,
                    "elapsed_sec": round(job_elapsed, 1),
                }
            )

    # Summary report
    total_elapsed = time.time() - overall_start
    print("\n" + "=" * 90)
    print("  SEEDING BATCH EXECUTION SUMMARY REPORT")
    print("=" * 90)
    fmt = "{:<35} | {:<12} | {:<9} | {:<7} | {:<7} | {:<10} | {:<6}"
    print(
        fmt.format(
            "Journal Title", "Status", "Harvested", "Fetched", "Parsed", "Normalized", "Time(s)"
        )
    )
    print("-" * 90)
    total_norm = 0
    total_harv = 0
    total_fetch = 0
    for r in summary_results:
        print(
            fmt.format(
                r["title"][:35],
                str(r["status"])[:12],
                str(r["harvested"]),
                str(r["fetched"]),
                str(r["parsed"]),
                str(r["normalized"]),
                str(r["elapsed_sec"]),
            )
        )
        if isinstance(r["normalized"], int):
            total_norm += r["normalized"]
        if isinstance(r["harvested"], int):
            total_harv += r["harvested"]
        if isinstance(r["fetched"], int):
            total_fetch += r["fetched"]
    print("-" * 90)
    print(f"  TOTALS: Harvested={total_harv}, Fetched={total_fetch}, Normalized={total_norm}")
    print(f"  Total Batch Time: {total_elapsed:.1f}s ({total_elapsed / 60:.2f} mins)")

    # MinIO Verification
    try:
        if storage_service.use_minio:
            prefix = f"{settings.MINIO_PREFIX}/"
            objects = list(
                storage_service.client.list_objects(
                    storage_service.bucket, prefix=prefix, recursive=True
                )
            )
            total_size_mb = sum(obj.size for obj in objects) / (1024 * 1024)
            print("\n  [MinIO Storage Status]")
            print(f"  Bucket: {storage_service.bucket}")
            print(f"  Raw files stored: {len(objects)} files ({total_size_mb:.2f} MB)")
            print("  Raw files retained permanently (no zero-disk cleanup): True")
        else:
            print("  [Storage Status] Local disk storage active.")
    except Exception as e:
        print(f"  [!] MinIO status check error: {e}")

    print("=" * 90)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed ~900 Open Access articles for ML training")
    parser.add_argument(
        "--target-per-journal",
        type=int,
        default=180,
        help="Number of articles to target per journal (default: 180)",
    )
    parser.add_argument(
        "--journal",
        type=str,
        default=None,
        help="Filter journal by key/name (e.g. 'plos_one', 'peerj_cs', 'all')",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Check metadata and OpenAlex availability without downloading",
    )
    parser.add_argument(
        "--year-from",
        type=int,
        default=2022,
        help="Publication start year (default: 2022)",
    )
    parser.add_argument(
        "--year-to",
        type=int,
        default=2024,
        help="Publication end year (default: 2024)",
    )
    parser.add_argument(
        "--skip-if-completed",
        action="store_true",
        help="Skip journals that already have target normalized articles in DB",
    )

    args = parser.parse_args()
    run_seeding(
        target_per_journal=args.target_per_journal,
        journal_filter=args.journal,
        dry_run=args.dry_run,
        year_from=args.year_from,
        year_to=args.year_to,
        skip_if_completed=args.skip_if_completed,
    )

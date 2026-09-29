"""
Automated Training Dataset Seeder for Member 3 (NLP / Style Miner) - PostgreSQL Edition

Seeds ~900 pure Open Access research articles across 5 gold OA journals:
1. PLOS ONE (Multidisciplinary Science & Engineering)
2. PeerJ Computer Science (Computer Science & AI)
3. BMC Bioinformatics (Bioinformatics & Computational Biology)
4. Frontiers in Artificial Intelligence (AI & Data Science)
5. Scientific Reports (Multidisciplinary & Natural Sciences)
"""

import argparse
import time
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.config import settings
from app.db.repositories.job_article_repo import job_article_repo
from app.db.repositories.job_repo import job_repo
from app.db.repositories.journal_config_repo import journal_config_repo
from app.db.repositories.journal_repo import journal_repo
from app.modules.journals.models import ArticleStatus, JobStatus
from app.pipeline.runner import run_pipeline_for_job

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
        "domain": "Computer Science & AI",
        "target_articles": 180,
    },
    {
        "key": "bmc_bioinformatics",
        "title": "BMC Bioinformatics",
        "openalex_id": "https://openalex.org/S5083654",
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
        "openalex_id": "https://openalex.org/S4210198083",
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
    meta: dict,
    target_articles: int,
    year_from: int,
    year_to: int,
):
    """Ensures journal and journal_configuration exist in PostgreSQL, updating targets if needed."""
    journal = journal_repo.get_by_openalex_id(meta["openalex_id"]) or (
        journal_repo.get_by_issn(meta["issn_l"]) if meta.get("issn_l") else None
    )

    if not journal:
        print(f"  [+] Creating new Journal record for: {meta['title']}")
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

        journal = journal_repo.create(
            {
                "openalex_id": meta["openalex_id"],
                "title": meta["title"],
                "issn_l": meta["issn_l"],
                "issns": meta["issns"],
                "publisher": meta["publisher"],
                "homepage_url": meta["homepage_url"],
                "works_count": works_count,
                "cited_by_count": cited_by_count,
            }
        )
    else:
        print(f"  [*] Found existing Journal: {journal.title} (ID: {journal.id})")

    config = journal_config_repo.get_active_configuration(str(journal.id))

    if not config:
        print(
            f"  [+] Creating Configuration: target={target_articles}, years={year_from}-{year_to}"
        )
        config = journal_config_repo.create(
            {
                "journal_id": str(journal.id),
                "domain": meta["domain"],
                "year_from": year_from,
                "year_to": year_to,
                "target_articles": target_articles,
                "is_active": True,
            }
        )
    else:
        print(
            f"  [*] Updating Configuration: target={target_articles}, years={year_from}-{year_to}"
        )
        updated_config = journal_config_repo.update(
            str(config.id),
            {
                "target_articles": target_articles,
                "year_from": year_from,
                "year_to": year_to,
                "domain": meta["domain"],
                "is_active": True,
            },
        )
        if updated_config:
            config = updated_config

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
    print("  JSM RESEARCH DATASET SEEDER — 900 PURE OPEN ACCESS ARTICLES (PostgreSQL)")
    print(f"  Timestamp: {datetime.now(UTC).isoformat()}")
    print(f"  Target per journal: {target_per_journal} articles")
    print(f"  Year range: {year_from} - {year_to}")
    print(f"  Dry run mode: {dry_run}")
    print(f"  Storage auto-cleanup disabled: {not settings.AUTO_CLEANUP_RAW_FILES}")
    print("=" * 80)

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

    summary_results: list[dict[str, Any]] = []
    overall_start = time.time()

    for idx, meta in enumerate(catalog, 1):
        print(
            f"\n[{idx}/{len(catalog)}] >>> Processing Journal: {meta['title']} ({meta['domain']})"
        )
        journal, config = ensure_journal_and_config(
            meta=meta,
            target_articles=target_per_journal,
            year_from=year_from,
            year_to=year_to,
        )

        normalized_count = job_article_repo.count_by_journal_and_status(
            str(journal.id), ArticleStatus.NORMALIZED
        )
        print(f"  [*] Current Normalized Articles in PostgreSQL: {normalized_count}")

        if skip_if_completed and normalized_count >= target_per_journal:
            print(
                f"  [✓] Journal already has {normalized_count} >= {target_per_journal} articles. Skipping."
            )
            summary_results.append(
                {
                    "title": journal.title,
                    "job_id": "SKIPPED",
                    "status": "COMPLETED (CACHED)",
                    "normalized": normalized_count,
                    "elapsed_sec": 0,
                }
            )
            continue

        if dry_run:
            print(f"  [DryRun] Would harvest {target_per_journal} articles into PostgreSQL.")
            summary_results.append(
                {
                    "title": journal.title,
                    "job_id": "DRY-RUN",
                    "status": "DRY-RUN",
                    "normalized": target_per_journal,
                    "elapsed_sec": 0,
                }
            )
            continue

        job = job_repo.create(
            {
                "journal_id": str(journal.id),
                "configuration_id": str(config.id),
                "status": JobStatus.PENDING,
                "current_step": "QUEUED",
                "progress": 0.0,
            }
        )
        job_id_str = str(job.id)
        print(f"  [+] Created AnalysisJob: {job_id_str}")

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
                    "status": result.get("status", "UNKNOWN"),
                    "normalized": result.get("normalized", 0),
                    "elapsed_sec": round(job_elapsed, 1),
                }
            )
        except Exception as e:
            job_elapsed = time.time() - job_start
            print(f"  [✗] Job {job_id_str} failed with error: {e}")
            summary_results.append(
                {
                    "title": meta["title"],
                    "job_id": job_id_str,
                    "status": f"FAILED: {e}",
                    "normalized": 0,
                    "elapsed_sec": round(job_elapsed, 1),
                }
            )

    overall_elapsed = time.time() - overall_start
    print("\n" + "=" * 80)
    print("  SEEDING SUMMARY REPORT")
    print("=" * 80)
    for r in summary_results:
        print(f"  {r['title']}: {r['status']} ({r['normalized']} articles, {r['elapsed_sec']}s)")
    print(f"  Total time: {overall_elapsed:.1f}s")
    print("=" * 80)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="JSM Open Access Dataset Seeder")
    parser.add_argument("--target", type=int, default=180, help="Target articles per journal")
    parser.add_argument("--journal", type=str, default=None, help="Filter to specific journal key")
    parser.add_argument("--dry-run", action="store_true", help="Dry run without downloading")
    parser.add_argument("--year-from", type=int, default=2022, help="Start year")
    parser.add_argument("--year-to", type=int, default=2024, help="End year")
    parser.add_argument("--skip-completed", action="store_true", help="Skip if already completed")
    args = parser.parse_args()

    run_seeding(
        target_per_journal=args.target,
        journal_filter=args.journal,
        dry_run=args.dry_run,
        year_from=args.year_from,
        year_to=args.year_to,
        skip_if_completed=args.skip_completed,
    )

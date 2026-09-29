import re
from collections.abc import Callable
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.journals.models import (
    AnalysisJob,
    ArticleStatus,
    JobArticle,
)
from app.pipeline.lease import assert_lease


class HarvesterStage:
    EXCLUDED_PATTERNS = [
        r"^editorial",
        r"^erratum",
        r"^corrigendum",
        r"^short review",
        r"^book review",
        r"^correspondence",
        r"^in memoriam",
        r"^author index",
        r"^call for papers",
    ]

    @classmethod
    def is_valid_research_article(cls, title: str, article_type: str) -> bool:
        if article_type.lower() not in ("article", "journal-article", "research-article"):
            return False
        clean_title = title.strip().lower()
        for pattern in cls.EXCLUDED_PATTERNS:
            if re.search(pattern, clean_title):
                return False
        return True

    @classmethod
    def _build_openalex_filter(cls, job: AnalysisJob) -> str:
        config = job.configuration
        journal = job.journal

        source_filter = ""
        if journal.openalex_id:
            clean_source_id = journal.openalex_id.split("/")[-1]
            source_filter = f"primary_location.source.id:{clean_source_id}"
        elif journal.issn_l:
            source_filter = f"primary_location.source.issn:{journal.issn_l}"

        year_from = config.year_from if config else 2020
        year_to = config.year_to if config else 2024
        year_filter = f"publication_year:{year_from}-{year_to}"
        type_filter = "type:article"
        return (
            f"{source_filter},{year_filter},{type_filter}"
            if source_filter
            else f"{year_filter},{type_filter}"
        )

    @classmethod
    def harvest_batch(
        cls,
        db: Session,
        job: AnalysisJob,
        needed: int,
        seen_dois: set[str],
        start_page: int = 1,
        max_page_limit: int = 50,
        lease_check: Callable[[], bool] | None = None,
    ) -> tuple[list[JobArticle], set[str], int, bool]:
        """Harvest up to `needed` unique research articles starting from `start_page`.

        Returns: (batch_articles, updated_seen_dois, next_page_cursor, is_exhausted)
        """
        if needed <= 0:
            return [], seen_dois, start_page, False

        full_filter = cls._build_openalex_filter(job)
        url = f"{settings.OPENALEX_BASE_URL}/works"
        page = start_page
        per_page = min(100, max(needed, 25))
        batch_articles: list[JobArticle] = []
        is_exhausted = False

        headers = {"User-Agent": f"JSM-Pipeline/1.0 (mailto:{settings.OPENALEX_EMAIL})"}
        params_base: dict[str, Any] = {
            "filter": full_filter,
            "per-page": per_page,
            "mailto": settings.OPENALEX_EMAIL,
            "sort": "cited_by_count:desc",
        }
        if settings.OPENALEX_API_KEY:
            params_base["api_key"] = settings.OPENALEX_API_KEY

        journal = job.journal

        with httpx.Client(timeout=settings.OPENALEX_TIMEOUT) as client:
            while len(batch_articles) < needed and page <= max_page_limit:
                params: dict[str, Any] = {**params_base, "page": page}
                try:
                    resp = client.get(url, params=params, headers=headers)
                    if resp.status_code != 200:
                        is_exhausted = True
                        break
                    data = resp.json()
                except Exception as e:
                    print(f"[HarvesterStage] Error fetching OpenAlex page {page}: {e}")
                    is_exhausted = True
                    break

                results = data.get("results", [])
                if not results:
                    is_exhausted = True
                    break

                for item in results:
                    doi = item.get("doi")
                    title = item.get("title") or item.get("display_name") or "Untitled"
                    pub_year = item.get("publication_year")
                    article_type = item.get("type", "article")

                    if not doi or doi in seen_dois:
                        continue
                    if not cls.is_valid_research_article(title, article_type):
                        continue

                    # Extract OA URL (avoiding graphical abstract images)
                    best_oa = item.get("best_oa_location") or {}
                    candidate_urls = [
                        best_oa.get("pdf_url"),
                        best_oa.get("landing_page_url"),
                        item.get("open_access", {}).get("oa_url"),
                    ]
                    for loc in item.get("locations", []):
                        if loc.get("pdf_url"):
                            candidate_urls.append(loc["pdf_url"])
                        if loc.get("landing_page_url"):
                            candidate_urls.append(loc["landing_page_url"])

                    oa_url = None
                    for u in candidate_urls:
                        if u and not any(
                            u.lower().split("?")[0].endswith(ext)
                            for ext in [".jpg", ".jpeg", ".png", ".gif", ".webp"]
                        ):
                            oa_url = u
                            break
                    license_str = best_oa.get("license")

                    # Bibliographic info
                    biblio = item.get("biblio") or {}
                    volume = str(biblio.get("volume")) if biblio.get("volume") else None
                    issue = str(biblio.get("issue")) if biblio.get("issue") else None

                    article = JobArticle(
                        job_id=job.id,
                        journal_id=journal.id,
                        doi=doi,
                        title=title,
                        year=pub_year,
                        volume=volume,
                        issue=issue,
                        article_type="article",
                        license=license_str,
                        oa_url=oa_url,
                        status=ArticleStatus.HARVESTED,
                    )
                    db.add(article)
                    seen_dois.add(doi)
                    batch_articles.append(article)

                    if len(batch_articles) >= needed:
                        break

                page += 1

        assert_lease(lease_check)
        db.commit()
        return batch_articles, seen_dois, page, is_exhausted

    @classmethod
    def run(
        cls,
        db: Session,
        job: AnalysisJob,
        lease_check: Callable[[], bool] | None = None,
    ) -> int:
        target_count = job.configuration.target_articles if job.configuration else 300
        existing_dois = set(
            db.scalars(select(JobArticle.doi).where(JobArticle.job_id == job.id)).all()
        )
        articles, _, _, _ = cls.harvest_batch(
            db=db,
            job=job,
            needed=target_count,
            seen_dois=existing_dois,
            start_page=1,
            max_page_limit=10,
            lease_check=lease_check,
        )
        return len(articles)

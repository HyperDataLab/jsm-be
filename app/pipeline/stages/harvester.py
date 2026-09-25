import re

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.journals.models import (
    AnalysisJob,
    ArticleStatus,
    JobArticle,
)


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
    def run(cls, db: Session, job: AnalysisJob) -> int:
        config = job.configuration
        journal = job.journal

        # Build OpenAlex filter
        # Prefer openalex_id, otherwise use ISSN
        source_filter = ""
        if journal.openalex_id:
            clean_source_id = journal.openalex_id.split("/")[-1]
            source_filter = f"primary_location.source.id:{clean_source_id}"
        elif journal.issn_l:
            source_filter = f"primary_location.source.issn:{journal.issn_l}"

        year_filter = f"publication_year:{config.year_from}-{config.year_to}"
        type_filter = "type:article"
        full_filter = (
            f"{source_filter},{year_filter},{type_filter}"
            if source_filter
            else f"{year_filter},{type_filter}"
        )

        url = f"{settings.OPENALEX_BASE_URL}/works"
        target_count = config.target_articles
        page = 1
        per_page = min(100, target_count)
        harvested_count = 0
        seen_dois = set()

        # Existing DOIs for this job to ensure idempotency
        existing_dois = set(
            db.scalars(select(JobArticle.doi).where(JobArticle.job_id == job.id)).all()
        )
        seen_dois.update(existing_dois)

        headers = {"User-Agent": f"JSM-Pipeline/1.0 (mailto:{settings.OPENALEX_EMAIL})"}
        params_base = {
            "filter": full_filter,
            "per-page": per_page,
            "mailto": settings.OPENALEX_EMAIL,
            "sort": "cited_by_count:desc",
        }
        if settings.OPENALEX_API_KEY:
            params_base["api_key"] = settings.OPENALEX_API_KEY

        with httpx.Client(timeout=settings.OPENALEX_TIMEOUT) as client:
            while len(seen_dois) < target_count:
                params = {**params_base, "page": page}
                resp = client.get(url, params=params, headers=headers)
                if resp.status_code != 200:
                    break
                data = resp.json()
                results = data.get("results", [])
                if not results:
                    break

                for item in results:
                    doi = item.get("doi")
                    title = item.get("title") or item.get("display_name") or "Untitled"
                    pub_year = item.get("publication_year")
                    article_type = item.get("type", "article")

                    if not doi:
                        continue
                    if doi in seen_dois:
                        continue
                    if not cls.is_valid_research_article(title, article_type):
                        continue

                    # Extract OA URL
                    best_oa = item.get("best_oa_location") or {}
                    oa_url = (
                        best_oa.get("pdf_url")
                        or best_oa.get("landing_page_url")
                        or item.get("open_access", {}).get("oa_url")
                    )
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
                    harvested_count += 1

                    if len(seen_dois) >= target_count:
                        break

                page += 1
                if page > 10:  # Safety boundary
                    break

        db.commit()
        return harvested_count

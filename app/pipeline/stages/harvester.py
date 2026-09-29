import re
from typing import Any

import httpx

from app.core.config import settings
from app.modules.journals.models import ArticleStatus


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
    def _build_openalex_filter(cls, job: Any) -> str:
        config = job.configuration if hasattr(job, "configuration") else job.get("configuration")
        journal = job.journal if hasattr(job, "journal") else job.get("journal")

        openalex_id = (
            journal.openalex_id
            if hasattr(journal, "openalex_id")
            else (journal.get("openalex_id") if journal else None)
        )
        issn_l = (
            journal.issn_l
            if hasattr(journal, "issn_l")
            else (journal.get("issn_l") if journal else None)
        )

        source_filter = ""
        if openalex_id:
            clean_source_id = openalex_id.split("/")[-1]
            source_filter = f"primary_location.source.id:{clean_source_id}"
        elif issn_l:
            source_filter = f"primary_location.source.issn:{issn_l}"

        year_from = (
            (config.year_from if hasattr(config, "year_from") else config.get("year_from"))
            if config
            else 2020
        )
        year_to = (
            (config.year_to if hasattr(config, "year_to") else config.get("year_to"))
            if config
            else 2024
        )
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
        job: Any,
        needed: int,
        seen_dois: set[str],
        start_page: int = 1,
        max_page_limit: int = 50,
    ) -> tuple[list[dict], set[str], int, bool]:
        """Harvest up to `needed` unique research articles starting from `start_page`.

        Returns: (batch_articles, updated_seen_dois, next_page_cursor, is_exhausted)
        """
        if needed <= 0:
            return [], seen_dois, start_page, False

        full_filter = cls._build_openalex_filter(job)
        url = f"{settings.OPENALEX_BASE_URL}/works"
        page = start_page
        per_page = min(100, max(needed, 25))
        batch_articles: list[dict] = []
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

                    article = {
                        "job_id": str(job.id),
                        "journal_id": str(
                            journal.id if hasattr(journal, "id") else journal.get("id")
                        ),
                        "doi": doi,
                        "title": title,
                        "year": pub_year,
                        "volume": volume,
                        "issue": issue,
                        "article_type": "article",
                        "license": license_str,
                        "oa_url": oa_url,
                        "status": ArticleStatus.HARVESTED,
                    }
                    seen_dois.add(doi)
                    batch_articles.append(article)

                    if len(batch_articles) >= needed:
                        break

                page += 1

        if batch_articles:
            from app.db.repositories.job_article_repo import job_article_repo

            job_article_repo.create_batch(batch_articles)
            # Re-fetch them so they have IDs
            fetched = job_article_repo.list_by_job(str(job.id), status=ArticleStatus.HARVESTED)
            # Sort by created_at desc and take len(batch_articles)
            fetched.sort(key=lambda x: str(x.get("created_at", "")), reverse=True)
            batch_articles = fetched[: len(batch_articles)]

        return batch_articles, seen_dois, page, is_exhausted

    @classmethod
    def run(cls, job: Any) -> int:
        from app.db.repositories.job_article_repo import job_article_repo

        target_count = job.configuration.get("target_articles", 300) if job.configuration else 300
        existing_dois = job_article_repo.get_seen_dois(str(job.id))

        articles, _, _, _ = cls.harvest_batch(
            job=job,
            needed=target_count,
            seen_dois=existing_dois,
            start_page=1,
            max_page_limit=10,
        )
        return len(articles)

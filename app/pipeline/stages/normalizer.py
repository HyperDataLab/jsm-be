from concurrent.futures import ThreadPoolExecutor
import re
from typing import Any

from app.core.config import settings
from app.db.repositories.job_article_repo import job_article_repo
from app.modules.journals.models import ArticleStatus


class NormalizerStage:
    @classmethod
    def map_section_type(cls, title: str) -> str:
        t = title.lower()
        if re.search(r"abstract", t):
            return "ABS"
        if re.search(r"introduction|problem statement|motivation", t):
            return "INTRO"
        if re.search(r"background|related work|prior work|literature review|state of the art", t):
            return "BG"
        if re.search(
            r"method|material|approach|framework|system design|architecture|implementation|experiment setup",
            t,
        ):
            return "METHOD"
        if re.search(r"result|finding|evaluation|empirical study|performance analysis", t):
            return "RESULT"
        if re.search(r"discussion|threat|implication|limitation", t):
            return "DISC"
        if re.search(r"conclusion|concluding remarks|summary and future", t):
            return "CONCL"
        return "METHOD"  # Default fallback

    @classmethod
    def split_sentences(cls, text: str) -> list[str]:
        sentences = re.split(r"(?<=[.!?])\s+", text)
        return [sentence.strip() for sentence in sentences if sentence.strip()]

    @classmethod
    def tokenize(cls, sentence: str) -> list[str]:
        return re.findall(r"\b[\w'-]+\b", sentence)

    @classmethod
    def _normalize_article(cls, article: Any) -> tuple[str, dict[str, Any]]:
        art_id = str(article.id if hasattr(article, "id") else article.get("id"))
        parsed = (
            article.parsed_data
            if hasattr(article, "parsed_data")
            else article.get("parsed_data")
        ) or {}
        raw_sections = parsed.get("sections", [])
        normalized_sections = []
        sentence_global_idx = 1

        for sec in raw_sections:
            orig_title = sec.get("title", "")
            norm_type = cls.map_section_type(orig_title)
            paragraphs = sec.get("paragraphs", [])
            section_sentences = []

            for paragraph in paragraphs:
                for sentence in cls.split_sentences(paragraph):
                    sentence_clean = sentence.strip()
                    if len(sentence_clean) < 10:
                        continue
                    section_sentences.append(
                        {
                            "sentence_id": f"s_{sentence_global_idx:04d}",
                            "text": sentence_clean,
                            "tokens": cls.tokenize(sentence_clean),
                        }
                    )
                    sentence_global_idx += 1

            if section_sentences:
                normalized_sections.append(
                    {
                        "type": norm_type,
                        "original_title": orig_title,
                        "sentences": section_sentences,
                    }
                )

        if not normalized_sections:
            return art_id, {
                "status": ArticleStatus.FAILED,
                "error_message": "Normalization resulted in empty sections",
            }

        return art_id, {
            "status": ArticleStatus.NORMALIZED,
            "normalized_data": {
                "article_id": art_id,
                "doi": article.doi if hasattr(article, "doi") else article.get("doi"),
                "title": article.title if hasattr(article, "title") else article.get("title"),
                "year": article.year if hasattr(article, "year") else article.get("year"),
                "sections": normalized_sections,
            },
            "error_message": None,
        }

    @classmethod
    def run(
        cls,
        job: Any,
        articles: list[Any] | None = None,
        max_workers: int | None = None,
    ) -> int:
        job_id_str = str(job.id if hasattr(job, "id") else job.get("id"))

        if articles is None:
            target_articles = job_article_repo.list_by_job(job_id_str, status=ArticleStatus.PARSED)
        else:
            target_articles = [
                a
                for a in articles
                if (a.status if hasattr(a, "status") else a.get("status")) == ArticleStatus.PARSED
            ]

        if not target_articles:
            return 0

        worker_limit = (
            max_workers
            if max_workers is not None
            else getattr(settings, "PIPELINE_CONCURRENCY", 5)
        )
        worker_count = min(max(1, int(worker_limit)), len(target_articles))
        normalized_count = 0

        # Each paper is independent; serialize SQLite writes on this thread.
        with ThreadPoolExecutor(
            max_workers=worker_count, thread_name_prefix="jsm-normalizer"
        ) as pool:
            for article, (art_id, updates) in zip(
                target_articles, pool.map(cls._normalize_article, target_articles), strict=True
            ):
                if hasattr(article, "status"):
                    for name, value in updates.items():
                        setattr(article, name, value)
                elif isinstance(article, dict):
                    article.update(updates)
                job_article_repo.update(art_id, updates)
                if updates["status"] == ArticleStatus.NORMALIZED:
                    normalized_count += 1

        return normalized_count

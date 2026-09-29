import re
from typing import Any

import nltk

from app.db.repositories.job_article_repo import job_article_repo
from app.modules.journals.models import ArticleStatus

try:
    nltk.data.find("tokenizers/punkt")
except LookupError:
    nltk.download("punkt", quiet=True)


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
        try:
            return nltk.sent_tokenize(text)
        except Exception:
            # Fallback regex splitter
            sentences = re.split(r"(?<=[.!?]) +", text)
            return [s.strip() for s in sentences if s.strip()]

    @classmethod
    def tokenize(cls, sentence: str) -> list[str]:
        try:
            return nltk.word_tokenize(sentence)
        except Exception:
            return sentence.split()

    @classmethod
    def run(
        cls,
        job: Any,
        articles: list[Any] | None = None,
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

        normalized_count = 0

        for article in target_articles:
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
                for p in paragraphs:
                    sentences = cls.split_sentences(p)
                    for s_text in sentences:
                        s_text_clean = s_text.strip()
                        if len(s_text_clean) < 10:
                            continue
                        tokens = cls.tokenize(s_text_clean)
                        section_sentences.append(
                            {
                                "sentence_id": f"s_{sentence_global_idx:04d}",
                                "text": s_text_clean,
                                "tokens": tokens,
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

            if normalized_sections:
                updates: dict[str, Any] = {
                    "status": ArticleStatus.NORMALIZED,
                    "normalized_data": {
                        "article_id": art_id,
                        "doi": article.doi if hasattr(article, "doi") else article.get("doi"),
                        "title": article.title
                        if hasattr(article, "title")
                        else article.get("title"),
                        "year": article.year if hasattr(article, "year") else article.get("year"),
                        "sections": normalized_sections,
                    },
                    "error_message": None,
                }
                if hasattr(article, "status"):
                    article.status = updates["status"]
                    article.normalized_data = updates["normalized_data"]
                    article.error_message = updates["error_message"]
                elif isinstance(article, dict):
                    article.update(updates)
                job_article_repo.update(art_id, updates)
                normalized_count += 1
            else:
                updates = {
                    "status": ArticleStatus.FAILED,
                    "error_message": "Normalization resulted in empty sections",
                }
                if hasattr(article, "status"):
                    article.status = updates["status"]
                    article.error_message = updates["error_message"]
                elif isinstance(article, dict):
                    article.update(updates)
                job_article_repo.update(art_id, updates)

        return normalized_count

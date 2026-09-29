import re
from collections.abc import Callable

import nltk
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.journals.models import AnalysisJob, ArticleStatus, JobArticle
from app.pipeline.lease import assert_lease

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
        db: Session,
        job: AnalysisJob,
        articles: list[JobArticle] | None = None,
        lease_check: Callable[[], bool] | None = None,
    ) -> int:
        if articles is None:
            stmt = select(JobArticle).where(
                JobArticle.job_id == job.id, JobArticle.status == ArticleStatus.PARSED
            )
            target_articles = list(db.scalars(stmt).all())
        else:
            target_articles = [a for a in articles if a.status == ArticleStatus.PARSED]

        normalized_count = 0

        for article in target_articles:
            parsed = article.parsed_data or {}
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
                article.status = ArticleStatus.NORMALIZED
                article.normalized_data = {
                    "article_id": str(article.id),
                    "doi": article.doi,
                    "title": article.title,
                    "year": article.year,
                    "sections": normalized_sections,
                }
                article.error_message = None
                normalized_count += 1
            else:
                article.status = ArticleStatus.FAILED
                article.error_message = "Normalization resulted in empty sections"

        assert_lease(lease_check)
        db.commit()
        return normalized_count

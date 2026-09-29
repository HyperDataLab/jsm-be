from __future__ import annotations

import re
import tempfile
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.journals.models import AnalysisJob, ArticleStatus, JobArticle
from app.pipeline.lease import assert_lease
from app.pipeline.parsers.document_parser import (
    DocumentParser,
    DocumentParserError,
    XmlDocumentParser,
)
from app.pipeline.parsers.parsed_document import DocumentMetadata
from app.pipeline.parsers.pymupdf4llm_parser import PyMuPDF4LLMParser
from app.pipeline.parsers.xml_serializer import ParsedDocumentXmlSerializer
from app.pipeline.storage import storage_service


class ParserStage:
    """Stage adapter that keeps storage/ORM concerns outside parser implementations."""

    @classmethod
    def clean_text(cls, text: str) -> str:
        return re.sub(r"\s+", " ", text).strip()

    @classmethod
    def parse_xml_structure(cls, xml_content: str | bytes) -> list[dict]:
        """Compatibility projection for callers that used the old helper directly."""

        parsed = XmlDocumentParser().parse(xml_content)
        return parsed.to_normalized_data()["sections"]

    @staticmethod
    def _is_xml(raw_storage_path: str, raw_bytes: bytes) -> bool:
        return raw_storage_path.lower().endswith(
            (".xml", ".tei", ".jats")
        ) or raw_bytes.lstrip().startswith(
            (b"<?xml", b"<TEI", b"<tei", b"<article", b"<article-set")
        )

    @classmethod
    def _select_parser(cls, raw_storage_path: str, raw_bytes: bytes) -> DocumentParser:
        if cls._is_xml(raw_storage_path, raw_bytes):
            return XmlDocumentParser()
        return PyMuPDF4LLMParser()

    @staticmethod
    def _canonical_object_name(article: JobArticle) -> str:
        article_key = str(article.id or article.doi).replace("/", "_")
        return f"parsed/{article.journal_id}/{article_key}/parsed-document.xml"

    @staticmethod
    def _is_staging_reference(reference: str) -> bool:
        return "staging" in reference.replace("\\", "/").split("/")

    @classmethod
    def _cleanup_source(cls, reference: str | None) -> None:
        if not reference or not cls._is_staging_reference(reference):
            return
        try:
            storage_service.delete_staging_object(reference)
        except Exception:
            # Cleanup is retried by the staging sweeper; it must not turn a
            # successfully published canonical document into a failed article.
            pass

    @classmethod
    def _persist_canonical_xml(cls, article: JobArticle, parsed_document) -> str:
        """Atomically stage XML before publishing it through the existing storage API."""

        object_name = cls._canonical_object_name(article)
        with tempfile.TemporaryDirectory(prefix="jsm-parsed-") as temp_dir:
            staged_path = ParsedDocumentXmlSerializer.write_atomic(
                parsed_document, Path(temp_dir) / "parsed-document.xml"
            )
            payload = staged_path.read_bytes()
        uploaded_path = storage_service.upload_bytes(
            object_name, payload, content_type="application/xml"
        )
        return uploaded_path if isinstance(uploaded_path, str) else object_name

    @classmethod
    def run(
        cls,
        db: Session,
        job: AnalysisJob,
        articles: list[JobArticle] | None = None,
        parser: DocumentParser | None = None,
        lease_check: Callable[[], bool] | None = None,
    ) -> int:
        if articles is None:
            stmt = select(JobArticle).where(
                JobArticle.job_id == job.id, JobArticle.status == ArticleStatus.FETCHED
            )
            target_articles = list(db.scalars(stmt).all())
        else:
            target_articles = [a for a in articles if a.status == ArticleStatus.FETCHED]

        parsed_count = 0

        for article in target_articles:
            if not article.raw_storage_path:
                article.status = ArticleStatus.FAILED
                article.error_message = "parser_input_missing: Missing storage path"
                assert_lease(lease_check)
                db.commit()
                continue

            source_reference = article.raw_storage_path
            try:
                if cls._is_staging_reference(source_reference):
                    raw_bytes = storage_service.get_staging_bytes(source_reference)
                else:
                    raw_bytes = storage_service.get_bytes(source_reference)
                if not raw_bytes:
                    raise DocumentParserError(
                        "Empty raw file", code="empty_source", capability="document"
                    )

                selected_parser = parser or cls._select_parser(source_reference, raw_bytes)
                parsed_document = selected_parser.parse(
                    raw_bytes,
                    metadata=DocumentMetadata(
                        title=article.title,
                        doi=article.doi,
                        year=article.year,
                    ),
                    checksum=article.checksum,
                )
                if not parsed_document.sections:
                    raise DocumentParserError(
                        "No valid textual sections could be parsed",
                        code="empty_document",
                        capability=parsed_document.source_kind.value,
                    )

                canonical_xml_path = cls._persist_canonical_xml(article, parsed_document)
                article.parsed_data = parsed_document.to_normalized_data(
                    canonical_xml_path=canonical_xml_path
                )
                article.checksum = article.checksum or parsed_document.checksum
                article.status = ArticleStatus.PARSED
                article.error_message = None
                parsed_count += 1
            except DocumentParserError as exc:
                capability = f" ({exc.capability})" if exc.capability else ""
                article.status = ArticleStatus.FAILED
                article.error_message = f"{exc.code}{capability}: {exc}"
            except Exception as exc:
                article.status = ArticleStatus.FAILED
                article.error_message = f"parser_error: {exc}"
            profile = getattr(settings, "RUNTIME_PROFILE", "server")
            if str(getattr(profile, "value", profile)).lower() == "desktop":
                article.raw_storage_path = None
            assert_lease(lease_check)
            db.commit()
            cls._cleanup_source(source_reference)

        return parsed_count

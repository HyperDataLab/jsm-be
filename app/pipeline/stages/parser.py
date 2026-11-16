import io
import re
from typing import Any

from bs4 import BeautifulSoup

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

from app.db.repositories.job_article_repo import job_article_repo
from app.modules.journals.models import ArticleStatus
from app.pipeline.markdown_adapter import MarkdownSectionParser
from app.pipeline.pdf_parser_client import pdf_parser_client
from app.pipeline.storage import storage_service


class ParserStage:
    _heading_pattern = re.compile(
        r"^(?:(?:\d+(?:\.\d+)*|[IVX]+)[.)]?\s+)?"
        r"(abstract|introduction|background|related work|literature review|"
        r"materials and methods|methodology|methods|results?|discussion|"
        r"limitations?|conclusion|acknowledg(?:e)?ments|references)\s*:?[.]?$",
        re.IGNORECASE,
    )

    @classmethod
    def clean_text(cls, text: str) -> str:
        import re

        text = re.sub(r"\s+", " ", text)
        return text.strip()

    @classmethod
    def parse_xml_structure(cls, xml_content: str | bytes) -> list[dict]:
        soup = BeautifulSoup(xml_content, "lxml-xml")

        # 1. Remove references / bibliography
        for tag in soup.find_all(["back", "ref-list", "div"]):
            if tag.get("type") in ("references", "bibliography") or tag.name == "ref-list":
                tag.decompose()

        # 2. Remove formulas / MathML
        for tag in soup.find_all(["formula", "disp-formula", "inline-formula"]):
            tag.decompose()

        # 3. Remove figure & table captions
        for tag in soup.find_all(["fig", "figure", "table-wrap", "caption"]):
            tag.decompose()

        sections = []

        # JATS and TEI XML sections: <sec>, <div type="...">
        sec_tags = soup.find_all(["sec", "div"])
        if sec_tags:
            for sec in sec_tags:
                title_elem = sec.find(["title", "head"])
                title = cls.clean_text(title_elem.get_text()) if title_elem else "Untitled Section"

                # Collect paragraphs
                paras = []
                for p in sec.find_all("p"):
                    p_text = cls.clean_text(p.get_text())
                    if len(p_text) > 20:
                        paras.append(p_text)

                if paras:
                    sections.append(
                        {
                            "title": title,
                            "paragraphs": paras,
                        }
                    )

        # Fallback if no sec/div tags, collect body paragraphs
        if not sections:
            body = soup.find(["body", "text"]) or soup
            paras = [
                cls.clean_text(p.get_text()) for p in body.find_all("p") if len(p.get_text()) > 30
            ]
            if paras:
                sections.append(
                    {
                        "title": "Main Content",
                        "paragraphs": paras,
                    }
                )

        return sections

    @classmethod
    def parse_pdf_structure(cls, pdf_bytes: bytes) -> list[dict]:
        """Extract headings and paragraphs with the bundled native PDF parser."""
        if PdfReader is None:
            return []
        reader = PdfReader(io.BytesIO(pdf_bytes), strict=False)
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
        if not text.strip():
            return []

        sections: list[dict] = []
        section_title = "Main Content"
        paragraphs: list[str] = []
        current_lines: list[str] = []

        def flush_paragraph() -> None:
            paragraph = cls.clean_text(" ".join(current_lines))
            current_lines.clear()
            if len(paragraph) > 20:
                paragraphs.append(paragraph)

        def flush_section() -> None:
            flush_paragraph()
            if paragraphs:
                sections.append({"title": section_title, "paragraphs": paragraphs.copy()})
                paragraphs.clear()

        for raw_line in text.splitlines():
            line = re.sub(r"\s+", " ", raw_line).strip()
            if not line:
                flush_paragraph()
                continue
            if cls._heading_pattern.match(line) and len(line) < 100:
                flush_section()
                section_title = re.sub(r"^(?:\d+(?:\.\d+)*|[IVX]+)[.)]?\s+", "", line)
                continue
            current_lines.append(line)

        flush_section()
        return sections

    @classmethod
    def run(
        cls,
        job: Any,
        articles: list[Any] | None = None,
    ) -> int:
        job_id_str = str(job.id if hasattr(job, "id") else job.get("id"))

        if articles is None:
            target_articles = job_article_repo.list_by_job(job_id_str, status=ArticleStatus.FETCHED)
        else:
            target_articles = [
                a
                for a in articles
                if (a.status if hasattr(a, "status") else a.get("status")) == ArticleStatus.FETCHED
            ]

        parsed_count = 0

        for article in target_articles:
            art_id = str(article.id if hasattr(article, "id") else article.get("id"))
            raw_storage_path = (
                article.raw_storage_path
                if hasattr(article, "raw_storage_path")
                else article.get("raw_storage_path")
            )

            if not raw_storage_path:
                updates: dict[str, Any] = {
                    "status": ArticleStatus.FAILED,
                    "error_message": "Missing storage path",
                }
                if hasattr(article, "status"):
                    article.status = updates["status"]
                    article.error_message = updates["error_message"]
                elif isinstance(article, dict):
                    article.update(updates)
                job_article_repo.update(art_id, updates)
                continue

            try:
                raw_bytes = storage_service.get_bytes(raw_storage_path)
                if not raw_bytes:
                    updates = {"status": ArticleStatus.FAILED, "error_message": "Empty raw file"}
                    if hasattr(article, "status"):
                        article.status = updates["status"]
                        article.error_message = updates["error_message"]
                    elif isinstance(article, dict):
                        article.update(updates)
                    job_article_repo.update(art_id, updates)
                    continue

                is_xml = (
                    raw_storage_path.endswith(".xml")
                    or raw_bytes.strip().startswith(b"<?xml")
                    or b"<article" in raw_bytes[:200]
                    or b"<TEI" in raw_bytes[:200]
                )
                is_md = raw_storage_path.endswith(".md")

                if is_xml:
                    xml_data = raw_bytes.decode("utf-8", errors="ignore")
                    sections = cls.parse_xml_structure(xml_data)
                elif is_md or not raw_bytes.startswith(b"%PDF"):
                    md_text = raw_bytes.decode("utf-8", errors="ignore")
                    sections = MarkdownSectionParser.parse_markdown_sections(md_text)
                else:
                    # Fallback for any legacy or raw PDF
                    try:
                        parsed = pdf_parser_client.parse_pdf_sync(raw_bytes)
                        md_text = parsed.get("markdown", "")
                        sections = MarkdownSectionParser.parse_markdown_sections(md_text)
                    except Exception as pe:
                        updates = {
                            "status": ArticleStatus.FAILED,
                            "error_message": f"PDF Parser error: {str(pe)}",
                        }
                        if hasattr(article, "status"):
                            article.status = updates["status"]
                            article.error_message = updates["error_message"]
                        elif isinstance(article, dict):
                            article.update(updates)
                        job_article_repo.update(art_id, updates)
                        continue
                if sections:
                    updates = {
                        "status": ArticleStatus.PARSED,
                        "parsed_data": {"sections": sections},
                        "error_message": None,
                    }
                    if hasattr(article, "status"):
                        article.status = updates["status"]
                        article.parsed_data = updates["parsed_data"]
                        article.error_message = updates["error_message"]
                    elif isinstance(article, dict):
                        article.update(updates)
                    job_article_repo.update(art_id, updates)
                    parsed_count += 1
                else:
                    updates = {
                        "status": ArticleStatus.FAILED,
                        "error_message": "No valid textual sections could be parsed from document",
                    }
                    if hasattr(article, "status"):
                        article.status = updates["status"]
                        article.error_message = updates["error_message"]
                    elif isinstance(article, dict):
                        article.update(updates)
                    job_article_repo.update(art_id, updates)
            except Exception as e:
                updates = {
                    "status": ArticleStatus.FAILED,
                    "error_message": f"Parser error: {str(e)}",
                }
                if hasattr(article, "status"):
                    article.status = updates["status"]
                    article.error_message = updates["error_message"]
                elif isinstance(article, dict):
                    article.update(updates)
                job_article_repo.update(art_id, updates)

        return parsed_count

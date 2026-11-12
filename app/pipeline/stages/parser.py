import io
import re

from bs4 import BeautifulSoup
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.journals.models import AnalysisJob, ArticleStatus, JobArticle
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
        db: Session,
        job: AnalysisJob,
        articles: list[JobArticle] | None = None,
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
                article.error_message = "Missing storage path"
                db.commit()
                continue

            try:
                raw_bytes = storage_service.get_bytes(article.raw_storage_path)
                if not raw_bytes:
                    article.status = ArticleStatus.FAILED
                    article.error_message = "Empty raw file"
                    db.commit()
                    continue

                if article.raw_storage_path.endswith(".xml") or raw_bytes.strip().startswith(
                    b"<?xml"
                ):
                    xml_data = raw_bytes.decode("utf-8", errors="ignore")
                    sections = cls.parse_xml_structure(xml_data)
                else:
                    sections = cls.parse_pdf_structure(raw_bytes)
                if sections:
                    article.status = ArticleStatus.PARSED
                    article.parsed_data = {"sections": sections}
                    article.error_message = None
                    parsed_count += 1
                else:
                    article.status = ArticleStatus.FAILED
                    article.error_message = "No readable text sections found in the source document"
            except Exception as e:
                article.status = ArticleStatus.FAILED
                article.error_message = f"Parser error: {str(e)}"
            db.commit()

        return parsed_count

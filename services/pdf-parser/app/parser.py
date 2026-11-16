from __future__ import annotations

import logging
from typing import Any

import pymupdf4llm

from app.schemas import PageChunk, PdfMetadata, PdfParseResponse

logger = logging.getLogger("pdf_parser.parser")


def parse_pdf_file(temp_path: str, filename: str) -> PdfParseResponse:
    """Parse a PDF file on disk using pymupdf4llm into structured Markdown and page chunks.

    Args:
        temp_path: Path to the temporary PDF file.
        filename: Original file name.

    Returns:
        PdfParseResponse with full markdown, page-by-page chunks, and metadata.
    """
    logger.info("Parsing PDF file: %s (path: %s)", filename, temp_path)

    raw_chunks: list[dict[str, Any]] | str = pymupdf4llm.to_markdown(
        temp_path,
        page_chunks=True,
    )

    pages: list[PageChunk] = []
    page_count = 0
    extracted_title: str | None = None
    extracted_author: str | None = None

    if isinstance(raw_chunks, list):
        for idx, chunk in enumerate(raw_chunks, start=1):
            text = chunk.get("text", "")
            meta = chunk.get("metadata", {}) or {}
            page_num = meta.get("page_number", idx)
            pages.append(PageChunk(page=page_num, text=text))

            if idx == 1:
                page_count = meta.get("page_count", len(raw_chunks))
                t = meta.get("title")
                a = meta.get("author")
                if t and str(t).strip():
                    extracted_title = str(t).strip()
                if a and str(a).strip():
                    extracted_author = str(a).strip()
        full_markdown = "\n\n".join(chunk.text for chunk in pages)
    elif isinstance(raw_chunks, str):
        full_markdown = raw_chunks
        pages.append(PageChunk(page=1, text=raw_chunks))
        page_count = 1
    else:
        full_markdown = ""

    metadata = PdfMetadata(
        title=extracted_title,
        author=extracted_author,
        page_count=page_count or len(pages),
    )

    return PdfParseResponse(
        filename=filename,
        markdown=full_markdown,
        pages=pages,
        metadata=metadata,
    )

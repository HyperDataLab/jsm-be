from __future__ import annotations

import asyncio
import io
import logging
from typing import Any

import httpx

from app.core.config import settings

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

logger = logging.getLogger("pdf_parser_client")


class PdfParserClient:
    """Parse PDFs locally for desktop runs and via the parser service on the server."""

    def __init__(self, base_url: str | None = None, timeout: float | None = None):
        self.base_url = (base_url or settings.PDF_PARSER_URL).rstrip("/")
        self.timeout = timeout or settings.PDF_PARSER_TIMEOUT

    def is_alive(self) -> bool:
        """Check if the pdf-parser service is healthy and responsive."""
        try:
            with httpx.Client(timeout=2.0) as client:
                resp = client.get(f"{self.base_url}/health")
                return resp.status_code == 200 and resp.json().get("status") == "ok"
        except Exception as e:
            logger.debug("PDF parser service health check failed: %s", e)
            return False

    async def is_alive_async(self) -> bool:
        """Asynchronous health check."""
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                resp = await client.get(f"{self.base_url}/health")
                return resp.status_code == 200 and resp.json().get("status") == "ok"
        except Exception as e:
            logger.debug("PDF parser service async health check failed: %s", e)
            return False

    def parse_pdf_sync(self, pdf_bytes: bytes, filename: str = "paper.pdf") -> dict[str, Any]:
        """Parse PDF bytes into text and page metadata.

        Returns:
            dict containing:
                - filename: str
                - markdown: str
                - pages: list[dict]
                - metadata: dict
        """
        if settings.LOCAL_MODE:
            return self._parse_pdf_locally(pdf_bytes, filename)

        url = f"{self.base_url}/parse"
        files = {
            "file": (filename, pdf_bytes, "application/pdf"),
        }
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(url, files=files)
            resp.raise_for_status()
            return resp.json()

    @staticmethod
    def _parse_pdf_locally(pdf_bytes: bytes, filename: str) -> dict[str, Any]:
        """Extract selectable text with pypdf for the self-contained desktop app."""
        if PdfReader is None:
            raise RuntimeError("pypdf is required for local PDF parsing")

        reader = PdfReader(io.BytesIO(pdf_bytes), strict=False)
        pages = [
            {"page": page_number, "text": page.extract_text() or ""}
            for page_number, page in enumerate(reader.pages, start=1)
        ]
        markdown = "\n\n".join(page["text"] for page in pages).strip()
        if len(markdown) < 100:
            raise ValueError("pypdf could not extract enough selectable text from the PDF")

        return {
            "filename": filename,
            "markdown": markdown,
            "pages": pages,
            "metadata": {"page_count": len(pages), "parser": "pypdf"},
        }

    def parse_pdf_to_markdown_sync(self, pdf_bytes: bytes, filename: str = "paper.pdf") -> str:
        """Convenience helper to directly return parsed Markdown text."""
        data = self.parse_pdf_sync(pdf_bytes=pdf_bytes, filename=filename)
        return data.get("markdown", "")

    async def parse_pdf(self, pdf_bytes: bytes, filename: str = "paper.pdf") -> dict[str, Any]:
        """Asynchronously parse PDF bytes locally or with the parser service."""
        if settings.LOCAL_MODE:
            return await asyncio.to_thread(self._parse_pdf_locally, pdf_bytes, filename)

        url = f"{self.base_url}/parse"
        files = {
            "file": (filename, pdf_bytes, "application/pdf"),
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(url, files=files)
            resp.raise_for_status()
            return resp.json()

    async def parse_pdf_to_markdown(self, pdf_bytes: bytes, filename: str = "paper.pdf") -> str:
        """Convenience async helper to return parsed Markdown text."""
        data = await self.parse_pdf(pdf_bytes=pdf_bytes, filename=filename)
        return data.get("markdown", "")


pdf_parser_client = PdfParserClient()

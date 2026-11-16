from __future__ import annotations

import logging
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger("pdf_parser_client")


class PdfParserClient:
    """HTTP Client connecting to the PyMuPDF4LLM FastAPI Microservice."""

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
        """Synchronously send PDF bytes to pdf-parser service and receive parsed JSON.

        Returns:
            dict containing:
                - filename: str
                - markdown: str
                - pages: list[dict]
                - metadata: dict
        """
        url = f"{self.base_url}/parse"
        files = {
            "file": (filename, pdf_bytes, "application/pdf"),
        }
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(url, files=files)
            resp.raise_for_status()
            return resp.json()

    def parse_pdf_to_markdown_sync(self, pdf_bytes: bytes, filename: str = "paper.pdf") -> str:
        """Convenience helper to directly return parsed Markdown text."""
        data = self.parse_pdf_sync(pdf_bytes=pdf_bytes, filename=filename)
        return data.get("markdown", "")

    async def parse_pdf(self, pdf_bytes: bytes, filename: str = "paper.pdf") -> dict[str, Any]:
        """Asynchronously send PDF bytes to pdf-parser service."""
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

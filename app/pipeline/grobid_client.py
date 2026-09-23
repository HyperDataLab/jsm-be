import httpx
from app.core.config import settings

class GrobidClient:
    def __init__(self, base_url: str | None = None):
        self.base_url = base_url or settings.GROBID_URL

    async def parse_pdf_to_tei_xml(self, pdf_bytes: bytes) -> str:
        """
        Sends PDF bytes to GROBID API /api/processFulltextDocument
        Returns TEI-XML string.
        """
        url = f"{self.base_url}/api/processFulltextDocument"
        files = {
            "input": ("article.pdf", pdf_bytes, "application/pdf"),
        }
        data = {
            "generateIDs": "1",
            "consolidateHeader": "1",
            "consolidateCitations": "0",
        }
        
        async with httpx.AsyncClient(timeout=settings.GROBID_TIMEOUT) as client:
            resp = await client.post(url, files=files, data=data)
            resp.raise_for_status()
            return resp.text

    def parse_pdf_sync(self, pdf_bytes: bytes) -> str:
        """Synchronous version for Celery / RQ worker."""
        url = f"{self.base_url}/api/processFulltextDocument"
        files = {
            "input": ("article.pdf", pdf_bytes, "application/pdf"),
        }
        data = {
            "generateIDs": "1",
            "consolidateHeader": "1",
            "consolidateCitations": "0",
        }
        with httpx.Client(timeout=settings.GROBID_TIMEOUT) as client:
            resp = client.post(url, files=files, data=data)
            resp.raise_for_status()
            return resp.text

grobid_client = GrobidClient()

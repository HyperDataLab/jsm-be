from app.core.config import settings
import hashlib
import re
import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.modules.journals.models import AnalysisJob, ArticleStatus, JobArticle
from app.pipeline.grobid_client import grobid_client
from app.pipeline.storage import storage_service

class FetcherStage:
    @classmethod
    def _clean_doi_for_filename(cls, doi: str) -> str:
        clean = re.sub(r"[^a-zA-Z0-9_\-\.]", "_", doi)
        return clean.strip("_")

    @classmethod
    def _resolve_download_url(cls, raw_url: str, doi: str) -> str:
        # 1. PLoS: Rewrite to native XML manuscript URL for instant 1s direct XML
        if "plos.org" in raw_url:
            if "type=printable" in raw_url:
                return raw_url.replace("type=printable", "type=manuscript")
            clean_doi = doi.replace("https://doi.org/", "").strip()
            return f"https://journals.plos.org/plosone/article/file?id={clean_doi}&type=manuscript"
        return raw_url

    @classmethod
    def run(cls, db: Session, job: AnalysisJob) -> int:
        stmt = (
            select(JobArticle)
            .where(JobArticle.job_id == job.id, JobArticle.status == ArticleStatus.HARVESTED)
        )
        articles = list(db.scalars(stmt).all())
        fetched_count = 0

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/xml, application/pdf, text/xml, text/html, */*;q=0.8"
        }

        with httpx.Client(timeout=settings.HTTP_DOWNLOAD_TIMEOUT, follow_redirects=True) as client:
            for article in articles:
                if not article.oa_url:
                    article.status = ArticleStatus.FAILED
                    article.error_message = "No Open Access full-text URL available"
                    db.commit()
                    continue

                try:
                    target_url = cls._resolve_download_url(article.oa_url, article.doi)
                    resp = client.get(target_url, headers=headers)

                    # Check if landing page HTML was returned
                    content_type = resp.headers.get("content-type", "").lower()
                    if "html" in content_type and not (resp.content[:100].strip().startswith(b"<?xml") or b"<article" in resp.content[:200]):
                        # Extract citation_pdf_url or citation_xml_url from meta tags
                        soup = BeautifulSoup(resp.text, "html.parser")
                        xml_meta = soup.find("meta", attrs={"name": "citation_xml_url"})
                        pdf_meta = soup.find("meta", attrs={"name": "citation_pdf_url"})

                        if xml_meta and xml_meta.get("content"):
                            resp = client.get(xml_meta["content"], headers=headers)
                        elif pdf_meta and pdf_meta.get("content"):
                            resp = client.get(pdf_meta["content"], headers=headers)

                    if resp.status_code != 200 or len(resp.content) < 500:
                        article.status = ArticleStatus.FAILED
                        article.error_message = f"HTTP {resp.status_code}: Unable to download full text content"
                        db.commit()
                        continue

                    # Detect content type
                    content_type = resp.headers.get("content-type", "").lower()
                    is_xml = (
                        "xml" in content_type
                        or resp.content[:100].strip().startswith(b"<?xml")
                        or b"<article" in resp.content[:200]
                        or b"<TEI" in resp.content[:200]
                    )
                    is_pdf = resp.content.startswith(b"%PDF") or "pdf" in content_type

                    xml_bytes = None
                    if is_xml:
                        # Native JATS/TEI XML
                        xml_bytes = resp.content
                    elif is_pdf:
                        # Canonical Conversion: PDF -> TEI-XML via GROBID
                        try:
                            tei_xml_text = grobid_client.parse_pdf_sync(resp.content)
                            xml_bytes = tei_xml_text.encode("utf-8")
                        except Exception as ge:
                            article.status = ArticleStatus.FAILED
                            article.error_message = f"GROBID PDF-to-XML conversion error: {str(ge)}"
                            db.commit()
                            continue
                    else:
                        article.status = ArticleStatus.FAILED
                        article.error_message = f"Unsupported content format: {content_type[:50]}"
                        db.commit()
                        continue

                    # Checksum & storage (ONLY XML!)
                    checksum = hashlib.sha256(xml_bytes).hexdigest()
                    doi_slug = cls._clean_doi_for_filename(article.doi)
                    object_name = f"raw/{article.journal_id}/{doi_slug}.xml"

                    storage_service.upload_bytes(
                        object_name,
                        xml_bytes,
                        content_type="application/xml"
                    )

                    article.status = ArticleStatus.FETCHED
                    article.raw_storage_path = object_name
                    article.checksum = checksum
                    article.error_message = None
                    fetched_count += 1
                except Exception as e:
                    article.status = ArticleStatus.FAILED
                    article.error_message = f"Network/Download error: {str(e)}"

                db.commit()

        return fetched_count

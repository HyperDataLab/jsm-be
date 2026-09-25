import hashlib
import re

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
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
    def _is_bot_interstitial(cls, resp: httpx.Response | None) -> bool:
        """Detect Cloudflare, Springer Nature or similar bot interstitial/challenge pages."""
        if not resp:
            return False
        content_type = resp.headers.get("content-type", "").lower()
        if "html" in content_type:
            if len(resp.content) < 15000 and (
                b"Content-Security-Policy" in resp.content
                or b"default-src 'self'" in resp.content
                or b"Just a moment..." in resp.content
                or b"challenges.cloudflare.com" in resp.content
                or b"cf-browser-verification" in resp.content
                or b"Enable JavaScript and cookies to continue" in resp.content
            ):
                return True
        return False

    @classmethod
    def _try_europe_pmc(cls, client: httpx.Client, doi: str) -> bytes | None:
        """Fallback to Europe PMC REST API to fetch native JATS XML with throttling and retry."""
        import time

        clean_doi = doi.replace("https://doi.org/", "").replace("http://dx.doi.org/", "").strip()
        query_url = f"https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=DOI:%22{clean_doi}%22&format=json"

        # Throttle 0.3s to respect Europe PMC API rate limits
        time.sleep(0.3)

        for attempt in range(2):
            try:
                r = client.get(query_url, timeout=15.0)
                if r.status_code in (429, 503):
                    time.sleep(1.5)
                    continue
                if r.status_code == 200:
                    results = r.json().get("resultList", {}).get("result", [])
                    if results and results[0].get("pmcid"):
                        pmcid = results[0]["pmcid"]
                        xml_url = (
                            f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"
                        )
                        time.sleep(0.2)
                        rx = client.get(xml_url, timeout=25.0)
                        if rx.status_code == 200 and len(rx.content) > 500:
                            return rx.content
                break
            except Exception as e:
                if attempt == 0:
                    time.sleep(1.0)
                else:
                    print(f"[FetcherStage] Europe PMC lookup exception for {doi}: {e}")
        return None

    @classmethod
    def run(cls, db: Session, job: AnalysisJob) -> int:
        stmt = select(JobArticle).where(
            JobArticle.job_id == job.id, JobArticle.status == ArticleStatus.HARVESTED
        )
        articles = list(db.scalars(stmt).all())
        fetched_count = 0

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/xml, application/pdf, text/xml, text/html, */*;q=0.8",
        }

        with httpx.Client(timeout=settings.HTTP_DOWNLOAD_TIMEOUT, follow_redirects=True) as client:
            for article in articles:
                xml_bytes: bytes | None = None
                resp: httpx.Response | None = None

                if not article.oa_url:
                    # Check Europe PMC before failing
                    epmc_xml = cls._try_europe_pmc(client, article.doi)
                    if not epmc_xml:
                        article.status = ArticleStatus.FAILED
                        article.error_message = "No Open Access full-text URL available"
                        db.commit()
                        continue
                    else:
                        xml_bytes = epmc_xml

                try:
                    if not xml_bytes and article.oa_url:
                        target_url = cls._resolve_download_url(article.oa_url, article.doi)
                        resp = client.get(target_url, headers=headers)

                        # Check if landing page HTML was returned
                        content_type = resp.headers.get("content-type", "").lower()
                        if "html" in content_type and not (
                            resp.content[:100].strip().startswith(b"<?xml")
                            or b"<article" in resp.content[:200]
                        ):
                            # Extract citation_pdf_url or citation_xml_url from meta tags
                            soup = BeautifulSoup(resp.text, "html.parser")
                            xml_meta = soup.find("meta", attrs={"name": "citation_xml_url"})
                            pdf_meta = soup.find("meta", attrs={"name": "citation_pdf_url"})

                            if xml_meta and xml_meta.get("content"):
                                resp = client.get(str(xml_meta["content"]), headers=headers)
                            elif pdf_meta and pdf_meta.get("content"):
                                resp = client.get(str(pdf_meta["content"]), headers=headers)

                        is_bot = cls._is_bot_interstitial(resp)
                        if resp.status_code != 200 or len(resp.content) < 500 or is_bot:
                            # Try Europe PMC fallback on 403, bot page, or non-200
                            epmc_xml = cls._try_europe_pmc(client, article.doi)
                            if epmc_xml:
                                xml_bytes = epmc_xml
                            else:
                                article.status = ArticleStatus.FAILED
                                err_prefix = (
                                    "Bot interstitial / challenge page"
                                    if is_bot
                                    else f"HTTP {resp.status_code}"
                                )
                                article.error_message = (
                                    f"{err_prefix}: Unable to download full text content"
                                )
                                db.commit()
                                continue

                        # If still no xml_bytes from Europe PMC fallback, detect from HTTP response
                        if not xml_bytes and resp:
                            content_type = resp.headers.get("content-type", "").lower()
                            is_xml = (
                                "xml" in content_type
                                or resp.content[:100].strip().startswith(b"<?xml")
                                or b"<article" in resp.content[:200]
                                or b"<TEI" in resp.content[:200]
                            )
                            is_pdf = resp.content.startswith(b"%PDF") or "pdf" in content_type

                            if is_xml:
                                xml_bytes = resp.content
                            elif is_pdf:
                                # PDF -> TEI-XML via GROBID
                                try:
                                    tei_xml_text = grobid_client.parse_pdf_sync(resp.content)
                                    xml_bytes = tei_xml_text.encode("utf-8")
                                except Exception as ge:
                                    # Try Europe PMC as second fallback if GROBID conversion fails
                                    epmc_xml = cls._try_europe_pmc(client, article.doi)
                                    if epmc_xml:
                                        xml_bytes = epmc_xml
                                    else:
                                        article.status = ArticleStatus.FAILED
                                        article.error_message = (
                                            f"GROBID PDF-to-XML conversion error: {str(ge)}"
                                        )
                                        db.commit()
                                        continue
                            else:
                                # Try Europe PMC before failing unsupported content
                                epmc_xml = cls._try_europe_pmc(client, article.doi)
                                if epmc_xml:
                                    xml_bytes = epmc_xml
                                else:
                                    article.status = ArticleStatus.FAILED
                                    article.error_message = (
                                        f"Unsupported content format: {content_type[:50]}"
                                    )
                                    db.commit()
                                    continue

                    if not xml_bytes:
                        continue

                    # Checksum & storage (ONLY XML!)
                    checksum = hashlib.sha256(xml_bytes).hexdigest()
                    doi_slug = cls._clean_doi_for_filename(article.doi)
                    object_name = f"raw/{article.journal_id}/{doi_slug}.xml"

                    storage_service.upload_bytes(
                        object_name, xml_bytes, content_type="application/xml"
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

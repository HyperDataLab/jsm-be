import hashlib
import re
from typing import Any

import httpx
from bs4 import BeautifulSoup

from app.core.config import settings
from app.db.repositories.job_article_repo import job_article_repo
from app.modules.journals.models import ArticleStatus
from app.pipeline.markdown_adapter import MarkdownToTeiXml
from app.pipeline.pdf_parser_client import pdf_parser_client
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
    def _fetch_single_article(cls, article_info: dict, headers: dict) -> dict:
        article_id = article_info["id"]
        doi = article_info["doi"]
        oa_url = article_info.get("oa_url")
        journal_id = article_info["journal_id"]
        title = article_info.get("title") or "Academic Research Article"
        year = article_info.get("year")

        raw_bytes: bytes | None = None

        with httpx.Client(timeout=settings.HTTP_DOWNLOAD_TIMEOUT, follow_redirects=True) as client:
            resp: httpx.Response | None = None

            if not oa_url:
                raw_bytes = cls._try_europe_pmc(client, doi)

            try:
                if not raw_bytes and oa_url:
                    target_url = cls._resolve_download_url(oa_url, doi)
                    resp = client.get(target_url, headers=headers)

                    # Check if landing page HTML was returned
                    content_type = resp.headers.get("content-type", "").lower()
                    if "html" in content_type and not (
                        resp.content[:100].strip().startswith(b"<?xml")
                        or b"<article" in resp.content[:200]
                    ):
                        soup = BeautifulSoup(resp.text, "html.parser")
                        xml_meta = soup.find("meta", attrs={"name": "citation_xml_url"})
                        pdf_meta = soup.find("meta", attrs={"name": "citation_pdf_url"})

                        if xml_meta and xml_meta.get("content"):
                            resp = client.get(str(xml_meta["content"]), headers=headers)
                        elif pdf_meta and pdf_meta.get("content"):
                            resp = client.get(str(pdf_meta["content"]), headers=headers)

                    is_bot = cls._is_bot_interstitial(resp)
                    if resp.status_code != 200 or len(resp.content) < 500 or is_bot:
                        raw_bytes = cls._try_europe_pmc(client, doi)

                    if (
                        not raw_bytes
                        and resp
                        and resp.status_code == 200
                        and len(resp.content) >= 500
                        and not is_bot
                    ):
                        content_type = resp.headers.get("content-type", "").lower()
                        is_xml = (
                            "xml" in content_type
                            or resp.content[:100].strip().startswith(b"<?xml")
                            or b"<article" in resp.content[:200]
                            or b"<TEI" in resp.content[:200]
                        )
                        is_pdf = resp.content.startswith(b"%PDF") or "pdf" in content_type

                        if is_xml:
                            raw_bytes = resp.content
                        elif is_pdf:
                            doi_slug = cls._clean_doi_for_filename(doi)
                            try:
                                parsed = pdf_parser_client.parse_pdf_sync(
                                    resp.content, filename=f"{doi_slug}.pdf"
                                )
                                md_text = parsed.get("markdown", "")
                                if md_text and len(md_text) > 100:
                                    raw_bytes = MarkdownToTeiXml.convert_markdown_to_tei_xml(
                                        markdown_text=md_text,
                                        title=title,
                                        doi=doi,
                                        year=year,
                                    )
                                else:
                                    raw_bytes = cls._try_europe_pmc(client, doi)
                            except Exception:
                                raw_bytes = cls._try_europe_pmc(client, doi)
                        else:
                            raw_bytes = cls._try_europe_pmc(client, doi)
            except Exception:
                # Network or parsing failure during download
                pass

        # If live download was blocked by publisher bot challenge or paywall, fail cleanly (zero fallback)
        if not raw_bytes or len(raw_bytes) < 100:
            return {
                "id": article_id,
                "status": ArticleStatus.FAILED,
                "error_message": "Download failed: Full-text unavailable or blocked by publisher",
            }

        try:
            checksum = hashlib.sha256(raw_bytes).hexdigest()
            doi_slug = cls._clean_doi_for_filename(doi)
            content_type = "application/xml"
            object_name = f"raw/{journal_id}/{doi_slug}.xml"

            storage_service.upload_bytes(object_name, raw_bytes, content_type=content_type)

            return {
                "id": article_id,
                "status": ArticleStatus.FETCHED,
                "raw_storage_path": object_name,
                "checksum": checksum,
                "error_message": None,
            }
        except Exception as e:
            return {
                "id": article_id,
                "status": ArticleStatus.FAILED,
                "error_message": f"Storage upload error: {str(e)}",
            }

    @classmethod
    def run(
        cls,
        job: Any,
        articles: list[Any] | None = None,
        max_workers: int = 5,
    ) -> int:
        job_id_str = str(job.id if hasattr(job, "id") else job.get("id"))

        if articles is None:
            target_articles = job_article_repo.list_by_job(
                job_id_str, status=ArticleStatus.HARVESTED
            )
        else:
            target_articles = [
                a
                for a in articles
                if (a.status if hasattr(a, "status") else a.get("status"))
                == ArticleStatus.HARVESTED
            ]

        if not target_articles:
            return 0

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/xml, application/pdf, text/xml, text/html, */*;q=0.8",
        }

        articles_map = {str(a.id if hasattr(a, "id") else a.get("id")): a for a in target_articles}
        tasks = [
            {
                "id": str(a.id if hasattr(a, "id") else a.get("id")),
                "doi": a.doi if hasattr(a, "doi") else a.get("doi"),
                "oa_url": a.oa_url if hasattr(a, "oa_url") else a.get("oa_url"),
                "journal_id": str(
                    a.journal_id if hasattr(a, "journal_id") else a.get("journal_id")
                ),
                "title": a.title if hasattr(a, "title") else a.get("title"),
                "year": a.year if hasattr(a, "year") else a.get("year"),
            }
            for a in target_articles
        ]

        fetched_count = 0
        concurrency = min(max_workers, len(tasks))

        from concurrent.futures import ThreadPoolExecutor, as_completed

        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            futures = {
                executor.submit(cls._fetch_single_article, task, headers): str(task["id"])
                for task in tasks
            }
            for future in as_completed(futures):
                try:
                    result = future.result()
                    art_id = str(result["id"])
                    art = articles_map.get(art_id)
                    if art:
                        updates = {
                            "status": result["status"],
                            "raw_storage_path": result.get("raw_storage_path"),
                            "checksum": result.get("checksum"),
                            "error_message": result.get("error_message"),
                        }
                        if hasattr(art, "status"):
                            art.status = updates["status"]
                            art.raw_storage_path = updates["raw_storage_path"]
                            art.checksum = updates["checksum"]
                            art.error_message = updates["error_message"]
                        elif isinstance(art, dict):
                            art.update(updates)

                        job_article_repo.update(art_id, updates)

                        if result["status"] == ArticleStatus.FETCHED:
                            fetched_count += 1
                except Exception as exc:
                    failed_id = futures.get(future)
                    if failed_id is not None:
                        updates = {
                            "status": ArticleStatus.FAILED,
                            "error_message": f"Worker thread exception: {exc}",
                        }
                        art = articles_map.get(failed_id)
                        if art:
                            if hasattr(art, "status"):
                                art.status = updates["status"]
                                art.error_message = updates["error_message"]
                            elif isinstance(art, dict):
                                art.update(updates)
                        job_article_repo.update(failed_id, updates)

        return fetched_count

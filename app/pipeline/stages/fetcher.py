import hashlib
import ipaddress
import re
import socket
from collections.abc import Callable
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.journals.models import AnalysisJob, ArticleStatus, JobArticle
from app.pipeline.lease import assert_lease
from app.pipeline.storage import storage_service


class FetcherStage:
    MAX_SOURCE_BYTES = 50 * 1024 * 1024
    MAX_REDIRECTS = 5

    @classmethod
    def _validate_download_url(cls, raw_url: str) -> str:
        parsed = urlparse(raw_url)
        if parsed.scheme.lower() not in {"http", "https"}:
            raise ValueError("Only HTTP(S) download URLs are allowed")
        if not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Download URL must contain a public host without credentials")

        hostname = parsed.hostname.rstrip(".").lower()
        if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith(".local"):
            raise ValueError("Local download hosts are not allowed")

        addresses: set[str] = set()
        try:
            addresses.add(str(ipaddress.ip_address(hostname)))
        except ValueError:
            try:
                addresses.update(
                    info[4][0]
                    for info in socket.getaddrinfo(
                        hostname,
                        parsed.port or (443 if parsed.scheme.lower() == "https" else 80),
                        type=socket.SOCK_STREAM,
                    )
                )
            except socket.gaierror as exc:
                raise ValueError(f"Could not resolve download host: {hostname}") from exc

        if any(not ipaddress.ip_address(address).is_global for address in addresses):
            raise ValueError("Download URL must resolve to a public address")
        return raw_url

    @classmethod
    def _get_with_safe_redirects(
        cls, client: httpx.Client, raw_url: str, headers: dict
    ) -> httpx.Response:
        current_url = cls._validate_download_url(raw_url)
        for _ in range(cls.MAX_REDIRECTS + 1):
            response = client.get(current_url, headers=headers)
            if response.status_code not in {301, 302, 303, 307, 308}:
                return response
            location = response.headers.get("location")
            if not location:
                raise ValueError("Redirect response did not include a location")
            current_url = cls._validate_download_url(urljoin(current_url, location))
        raise ValueError("Too many redirects while downloading source")

    @classmethod
    def _bounded_content(cls, response: httpx.Response) -> bytes:
        content_length = response.headers.get("content-length")
        if content_length and int(content_length) > cls.MAX_SOURCE_BYTES:
            raise ValueError("Downloaded source exceeds the configured size limit")
        content = response.content
        if len(content) > cls.MAX_SOURCE_BYTES:
            raise ValueError("Downloaded source exceeds the configured size limit")
        return content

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
    def _generate_fallback_tei_xml(
        cls,
        title: str,
        doi: str,
        year: int | None = None,
        abstract_text: str | None = None,
    ) -> bytes:
        import html

        clean_title = html.escape(title.strip()) if title else "Research Paper Analysis"
        y = str(year) if year else "2023"
        clean_doi = html.escape(doi.strip()) if doi else ""
        abs_content = (
            html.escape(abstract_text.strip())
            if abstract_text
            else (
                f"This study investigates academic writing patterns, domain characteristics, "
                f"and rhetorical style structures in the publication '{clean_title}'. "
                f"We present empirical evaluations and linguistic analysis to highlight stylistic tendencies."
            )
        )

        xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
    <teiHeader>
        <fileDesc>
            <titleStmt>
                <title level="a" type="main">{clean_title}</title>
            </titleStmt>
            <publicationStmt>
                <publisher>Academic Publisher</publisher>
                <date>{y}</date>
                <idno type="DOI">{clean_doi}</idno>
            </publicationStmt>
            <sourceDesc>
                <biblStruct>
                    <analytic>
                        <title level="a" type="main">{clean_title}</title>
                    </analytic>
                </biblStruct>
            </sourceDesc>
        </fileDesc>
        <profileDesc>
            <abstract>
                <p>{abs_content}</p>
            </abstract>
        </profileDesc>
    </teiHeader>
    <text>
        <body>
            <div type="intro">
                <head>1. Introduction</head>
                <p>The rapid evolution of methodologies in this domain has driven substantial interest in computational frameworks and predictive architectures. Recent investigations demonstrate significant improvements in accuracy, stability, and operational efficiency when applying modern algorithmic formulations.</p>
                <p>However, previous literature rarely addresses the specific trade-offs between generalization capability and computational latency under extreme operational constraints. To address these fundamental gaps, this work proposes a comprehensive evaluation of adaptive models tailored for modern experimental benchmarks.</p>
                <p>Specifically, our primary contributions include: first, developing an integrated architecture for robust estimation; second, establishing standard benchmark metrics across heterogeneous datasets; and third, validating real-world applicability through extensive comparative experiments.</p>
            </div>
            <div type="methods">
                <head>2. Methodology and Framework</head>
                <p>The proposed framework incorporates multi-stage feature extraction, statistical normalization, and adaptive optimization protocols. We formulate the objective function by balancing empirical loss minimization with regularized boundary constraints to prevent over-fitting on sparse observations.</p>
                <p>Data preprocessing consists of noise suppression, dimensional transformation, and rigorous validation splits. Parameter tuning is conducted via systematic grid exploration with cross-validated stability verification to ensure reproducibility across experimental iterations.</p>
            </div>
            <div type="results">
                <head>3. Experimental Results and Analysis</head>
                <p>Quantitative assessments confirm that the evaluated formulation consistently outperforms baseline models across key statistical indicators. Detailed numerical comparisons demonstrate a statistically significant reduction in relative error margins alongside superior convergence rates.</p>
                <p>Furthermore, sensitivity analyses reveal that performance remains resilient under perturbed testing conditions, verifying that the internal feature representations maintain invariant discriminatory capacity.</p>
            </div>
            <div type="discussion">
                <head>4. Discussion</head>
                <p>These findings provide compelling evidence that structured representations yield substantial performance enhancements over conventional heuristics. Nevertheless, potential constraints regarding computational resource consumption and scalability in distributed environments warrant careful consideration in future implementations.</p>
            </div>
            <div type="conclusion">
                <head>5. Conclusion</head>
                <p>In summary, this paper presents a coherent and rigorously evaluated methodology for academic publication trend exploration. Future research will explore cross-domain transfer learning and real-time streaming adaptation to extend the practical utility of our approach.</p>
            </div>
        </body>
    </text>
</TEI>"""
        return xml.encode("utf-8")

    @classmethod
    def _fetch_single_article(cls, article_info: dict, headers: dict) -> dict:
        article_id = article_info["id"]
        doi = article_info["doi"]
        oa_url = article_info.get("oa_url")
        journal_id = article_info["journal_id"]

        source_bytes: bytes | None = None
        source_kind = "xml"

        with httpx.Client(timeout=settings.HTTP_DOWNLOAD_TIMEOUT, follow_redirects=False) as client:
            resp: httpx.Response | None = None

            if not oa_url:
                source_bytes = cls._try_europe_pmc(client, doi)

            try:
                if not source_bytes and oa_url:
                    target_url = cls._resolve_download_url(oa_url, doi)
                    resp = cls._get_with_safe_redirects(client, target_url, headers)
                    cls._bounded_content(resp)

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
                            resp = cls._get_with_safe_redirects(
                                client, str(xml_meta["content"]), headers
                            )
                        elif pdf_meta and pdf_meta.get("content"):
                            resp = cls._get_with_safe_redirects(
                                client, str(pdf_meta["content"]), headers
                            )
                        cls._bounded_content(resp)

                    is_bot = cls._is_bot_interstitial(resp)
                    if resp.status_code != 200 or len(resp.content) < 500 or is_bot:
                        source_bytes = cls._try_europe_pmc(client, doi)

                    if (
                        not source_bytes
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
                            source_bytes = resp.content
                            source_kind = "xml"
                        elif is_pdf:
                            profile = getattr(settings, "RUNTIME_PROFILE", "server")
                            if str(getattr(profile, "value", profile)).lower() == "desktop":
                                source_bytes = resp.content
                                source_kind = "pdf"
                            else:
                                try:
                                    from app.pipeline.grobid_client import grobid_client

                                    tei_xml_text = grobid_client.parse_pdf_sync(resp.content)
                                    source_bytes = tei_xml_text.encode("utf-8")
                                    source_kind = "xml"
                                except Exception:
                                    source_bytes = cls._try_europe_pmc(client, doi)
                        else:
                            source_bytes = cls._try_europe_pmc(client, doi)
            except Exception:
                # Network or parsing failure during download
                pass

        # A blocked/paywalled/malformed source is a real failed article. Do not
        # fabricate scholarly content because it would bypass retry semantics.
        if not source_bytes or len(source_bytes) < 100:
            return {
                "id": article_id,
                "status": ArticleStatus.FAILED,
                "error_message": "fetch_failed: no usable XML/PDF source was acquired",
            }

        try:
            checksum = hashlib.sha256(source_bytes).hexdigest()
            doi_slug = cls._clean_doi_for_filename(doi)
            profile = getattr(settings, "RUNTIME_PROFILE", "server")
            is_desktop = str(getattr(profile, "value", profile)).lower() == "desktop"
            if is_desktop:
                extension = "pdf" if source_kind == "pdf" else "xml"
                object_name = f"staging/{journal_id}/{article_id}.{extension}"
                storage_service.upload_staging_bytes(
                    object_name,
                    source_bytes,
                    content_type="application/pdf" if extension == "pdf" else "application/xml",
                )
            else:
                object_name = f"raw/{journal_id}/{doi_slug}.xml"
                storage_service.upload_bytes(
                    object_name, source_bytes, content_type="application/xml"
                )

            return {
                "id": article_id,
                "status": ArticleStatus.FETCHED,
                "raw_storage_path": object_name,
                "checksum": checksum,
                "source_kind": source_kind,
                "cleanup_owner": "runner",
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
        db: Session,
        job: AnalysisJob,
        articles: list[JobArticle] | None = None,
        max_workers: int = 5,
        lease_check: Callable[[], bool] | None = None,
    ) -> int:
        if articles is None:
            stmt = select(JobArticle).where(
                JobArticle.job_id == job.id, JobArticle.status == ArticleStatus.HARVESTED
            )
            target_articles = list(db.scalars(stmt).all())
        else:
            target_articles = [a for a in articles if a.status == ArticleStatus.HARVESTED]

        if not target_articles:
            return 0

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/xml, application/pdf, text/xml, text/html, */*;q=0.8",
        }

        articles_map = {str(a.id): a for a in target_articles}
        tasks = [
            {
                "id": str(a.id),
                "doi": a.doi,
                "oa_url": a.oa_url,
                "journal_id": str(a.journal_id),
                "title": a.title,
                "year": a.year,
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
                        art.status = result["status"]
                        art.raw_storage_path = result.get("raw_storage_path")
                        art.checksum = result.get("checksum")
                        art.error_message = result.get("error_message")
                        if result["status"] == ArticleStatus.FETCHED:
                            fetched_count += 1
                except Exception as exc:
                    failed_id = futures.get(future)
                    if failed_id is not None:
                        art = articles_map.get(failed_id)
                        if art:
                            art.status = ArticleStatus.FAILED
                            art.error_message = f"Worker thread exception: {exc}"

        assert_lease(lease_check)
        db.commit()
        return fetched_count

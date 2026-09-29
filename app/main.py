"""
FastAPI Application Entrypoint - System Journal Miner (Hyperdatalab).
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from app.api.router import api_v1_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # The deployment's db-init service creates the PostgreSQL schema before startup.
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="System Journal Miner API",
        description="Backend REST API - Hyperdatalab",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # ── CORS Middleware ───────────────────────────────────────────
    cors_origins = list(settings.CORS_ORIGINS)
    if "null" not in cors_origins:
        cors_origins.append("null")
    if "http://localhost:8000" not in cors_origins:
        cors_origins.append("http://localhost:8000")
    if "http://127.0.0.1:8000" not in cors_origins:
        cors_origins.append("http://127.0.0.1:8000")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_origin_regex=".*",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Exception Handlers ────────────────────────────────────────
    register_exception_handlers(app)

    # ── API Routers ───────────────────────────────────────────────
    app.include_router(api_v1_router, prefix=settings.API_V1_PREFIX)

    # ── Health Check ──────────────────────────────────────────────
    @app.get("/health", tags=["Health"], summary="System Health Check")
    def health_check():
        return {
            "status": "ok",
            "system": "System Journal Miner",
            "organization": "Hyperdatalab",
            "environment": settings.ENVIRONMENT,
            "version": "1.0.0",
        }

    # ── Live Monitoring Dashboard ────────────────────────────────
    @app.get(
        "/monitor",
        response_class=HTMLResponse,
        tags=["Monitoring"],
        summary="Dataset Seeder Live Monitor",
    )
    @app.get(
        "/monitor.html",
        response_class=HTMLResponse,
        tags=["Monitoring"],
        include_in_schema=False,
    )
    def monitor_page():
        import os

        monitor_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "monitor.html")
        if os.path.exists(monitor_path):
            with open(monitor_path, encoding="utf-8") as f:
                return f.read()
        return "<h1>Monitor dashboard file not found</h1>"

    @app.get(
        "/api/v1/monitor/stats",
        tags=["Monitoring"],
        summary="Real-time Pipeline & Seeding Statistics",
    )
    def monitor_stats():
        import json

        from app.pipeline.queue import get_redis_connection

        cache_key = "monitor:stats:v1"
        cache_ttl_seconds = 300
        cache = None
        try:
            cache = get_redis_connection()
            cached_stats = cache.get(cache_key)
        except Exception as cache_error:
            # Keep monitoring available if Redis is temporarily unavailable.
            logger.warning("Monitor stats cache unavailable: %s", cache_error)
            cache = None
            cached_stats = None
        if cached_stats:
            try:
                return json.loads(cached_stats)
            except (TypeError, ValueError) as cache_error:
                logger.warning("Ignoring invalid cached monitor stats: %s", cache_error)

        from app.pipeline.pdf_parser_client import pdf_parser_client
        from app.pipeline.storage import storage_service

        # PDF Parser microservice status
        pdf_parser_alive = pdf_parser_client.is_alive()

        # Storage stats (Cloudinary / Local Fallback)
        storage_count = 0
        storage_size_mb = 0.0
        try:
            storage_count, storage_size_mb = storage_service.get_stats(
                prefix=f"{settings.STORAGE_PREFIX}/"
            )
        except Exception:
            pass

        try:
            from app.db.postgres import FieldFilter, get_postgres_client

            f_db = get_postgres_client()
            total_normalized = (
                f_db.collection("job_articles")
                .where(filter=FieldFilter("status", "==", "NORMALIZED"))
                .count()
                .get()[0][0]
                .value
            )
            total_articles = f_db.collection("job_articles").count().get()[0][0].value
            total_failed = (
                f_db.collection("job_articles")
                .where(filter=FieldFilter("status", "==", "FAILED"))
                .count()
                .get()[0][0]
                .value
            )

            from concurrent.futures import ThreadPoolExecutor

            # Map configs and latest jobs
            # Only load configurations for the journals displayed below.
            target_issns = ["1932-6203", "2376-5992", "1471-2105", "2624-8212", "2045-2322"]
            target_j_docs = list(
                f_db.collection("journals")
                .where(filter=FieldFilter("issn_l", "in", target_issns))
                .limit(5)
                .stream()
            )
            if len(target_j_docs) < 5:
                selected_j_docs = list(f_db.collection("journals").limit(5).stream())
            else:
                selected_j_docs = target_j_docs

            selected_j = [dict(d.to_dict(), doc_id=d.id) for d in selected_j_docs]
            selected_journal_ids = [str(j.get("id") or j["doc_id"]) for j in selected_j]
            cfg_docs = {}
            if selected_journal_ids:
                cfg_docs = {
                    str(d.to_dict().get("journal_id")): d.to_dict()
                    for d in f_db.collection("journal_configurations")
                    .where(filter=FieldFilter("journal_id", "in", selected_journal_ids))
                    .stream()
                }
            # A bounded recent window is enough to find the latest displayed jobs.
            all_jobs = [
                d.to_dict()
                for d in f_db.collection("analysis_jobs")
                .order_by("created_at", direction="DESCENDING")
                .limit(20)
                .stream()
            ]
            all_jobs.sort(key=lambda x: str(x.get("created_at", "")), reverse=True)
            latest_jobs = {}
            for job in all_jobs:
                jid = str(job.get("journal_id", ""))
                if jid and jid not in latest_jobs:
                    latest_jobs[jid] = job

            def fetch_journal_counts(j_dict):
                jid = str(j_dict.get("id") or j_dict.get("doc_id"))
                try:
                    norm = (
                        f_db.collection("job_articles")
                        .where(filter=FieldFilter("journal_id", "==", jid))
                        .where(filter=FieldFilter("status", "==", "NORMALIZED"))
                        .count()
                        .get()[0][0]
                        .value
                    )
                    tot = (
                        f_db.collection("job_articles")
                        .where(filter=FieldFilter("journal_id", "==", jid))
                        .count()
                        .get()[0][0]
                        .value
                    )
                except Exception:
                    norm, tot = 0, 0
                return jid, (norm, tot)

            with ThreadPoolExecutor(max_workers=min(8, len(selected_j))) as executor:
                counts_map = dict(executor.map(fetch_journal_counts, selected_j))

            journals_data = []
            for j in selected_j:
                j_id = str(j.get("id") or j.get("doc_id"))
                cfg = cfg_docs.get(j_id, {})
                latest_job = latest_jobs.get(j_id, {})
                target = cfg.get("target_articles", 180)
                j_norm, j_total = counts_map.get(j_id, (0, 0))

                journals_data.append(
                    {
                        "id": j_id,
                        "title": j.get("title", ""),
                        "issn_l": j.get("issn_l", ""),
                        "domain": cfg.get("domain", "Open Access"),
                        "target": target,
                        "normalized": j_norm,
                        "total_harvested": j_total,
                        "status": latest_job.get("status", "NOT_STARTED"),
                        "current_step": latest_job.get("current_step", "IDLE"),
                        "progress": float(latest_job.get("progress", 0.0)),
                        "job_id": str(latest_job.get("id")) if latest_job.get("id") else None,
                    }
                )

            # Sort journals by harvested count descending
            journals_data.sort(key=lambda x: x["total_harvested"], reverse=True)

            # Recent articles from PostgreSQL
            recent_stream = (
                f_db.collection("job_articles")
                .order_by("updated_at", direction="DESCENDING")
                .limit(15)
                .stream()
            )
            recent_articles = [
                {
                    "id": doc.id,
                    "title": doc.to_dict().get("title", ""),
                    "doi": doc.to_dict().get("doi", ""),
                    "status": doc.to_dict().get("status", "HARVESTED"),
                    "raw_storage_path": doc.to_dict().get("raw_storage_path"),
                    "error_message": doc.to_dict().get("error_message"),
                    "updated_at": str(doc.to_dict().get("updated_at", ""))
                    if doc.to_dict().get("updated_at")
                    else None,
                }
                for doc in recent_stream
            ]

        except Exception as err:
            logger.error("Database monitor stats query error: %s", err)
            raise HTTPException(status_code=500, detail=f"Database error: {str(err)}") from err

        stats_payload = {
            "summary": {
                "total_target": 900,
                "total_normalized": total_normalized,
                "total_articles": total_articles,
                "total_failed": total_failed,
                "raw_files": storage_count,
                "raw_size_mb": storage_size_mb,
                "minio_raw_files": storage_count,  # Backward compatibility
                "minio_size_mb": storage_size_mb,  # Backward compatibility
                "storage_provider": "cloudinary"
                if storage_service.use_cloudinary
                else "local_disk",
                "cloudinary_active": storage_service.use_cloudinary,
                "pdf_parser_alive": pdf_parser_alive,
                "grobid_alive": pdf_parser_alive,  # Backward compatibility
                "auto_cleanup_disabled": not settings.AUTO_CLEANUP_RAW_FILES,
            },
            "journals": journals_data,
            "recent_articles": recent_articles,
        }
        if cache is not None:
            try:
                cache.setex(cache_key, cache_ttl_seconds, json.dumps(stats_payload))
            except Exception as cache_error:
                logger.warning("Could not cache monitor stats: %s", cache_error)
        return stats_payload

    return app


app = create_app()

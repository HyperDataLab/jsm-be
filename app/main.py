"""
FastAPI Application Entrypoint - System Journal Miner (Hyperdatalab).
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from app.api.router import api_v1_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        from app.core.database import Base, get_engine
        from app.modules.student import models as _student_models  # noqa: F401
        from app.modules.users import models as _user_models  # noqa: F401

        Base.metadata.create_all(bind=get_engine())
    except Exception as e:
        logger.warning(f"Database table check warning: {e}")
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
        from sqlalchemy import func, select

        from app.core.database import get_session_factory
        from app.modules.journals.models import (
            AnalysisJob,
            ArticleStatus,
            JobArticle,
            Journal,
            JournalConfiguration,
        )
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
            from app.core.firebase import get_firestore_client
            from google.cloud import firestore
            from google.cloud.firestore_v1.base_query import FieldFilter

            f_db = get_firestore_client()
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
            cfg_docs = {
                str(d.to_dict().get("journal_id")): d.to_dict()
                for d in f_db.collection("journal_configurations").stream()
            }
            all_jobs = [d.to_dict() for d in f_db.collection("analysis_jobs").stream()]
            all_jobs.sort(key=lambda x: str(x.get("created_at", "")), reverse=True)
            latest_jobs = {}
            for job in all_jobs:
                jid = str(job.get("journal_id", ""))
                if jid and jid not in latest_jobs:
                    latest_jobs[jid] = job

            # Target 5 key OA journals for display (or top 5)
            target_issns = ["1932-6203", "2376-5992", "1471-2105", "2624-8212", "2045-2322"]
            all_j_docs = [dict(d.to_dict(), doc_id=d.id) for d in f_db.collection("journals").stream()]
            selected_j = [j for j in all_j_docs if j.get("issn_l") in target_issns]
            if len(selected_j) < 5:
                selected_j = all_j_docs[:5]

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

            # Recent articles from Firestore
            recent_stream = (
                f_db.collection("job_articles")
                .order_by("updated_at", direction=firestore.Query.DESCENDING)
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
            logger.warning("Firestore monitor stats fallback to Postgres: %s", err)
            db_factory = get_session_factory()
            with db_factory() as db:
                total_normalized = (
                    db.scalar(
                        select(func.count(JobArticle.id)).where(
                            JobArticle.status == ArticleStatus.NORMALIZED
                        )
                    )
                    or 0
                )
                total_articles = db.scalar(select(func.count(JobArticle.id))) or 0
                total_failed = (
                    db.scalar(
                        select(func.count(JobArticle.id)).where(
                            JobArticle.status == ArticleStatus.FAILED
                        )
                    )
                    or 0
                )

                journals_data = []
                journals = db.query(Journal).all()
                for j in journals:
                    cfg = db.query(JournalConfiguration).filter_by(journal_id=j.id).first()
                    latest_job = (
                        db.query(AnalysisJob)
                        .filter_by(journal_id=j.id)
                        .order_by(AnalysisJob.created_at.desc())
                        .first()
                    )
                    j_norm = (
                        db.scalar(
                            select(func.count(JobArticle.id)).where(
                                JobArticle.journal_id == j.id,
                                JobArticle.status == ArticleStatus.NORMALIZED,
                            )
                        )
                        or 0
                    )
                    j_total = (
                        db.scalar(
                            select(func.count(JobArticle.id)).where(JobArticle.journal_id == j.id)
                        )
                        or 0
                    )
                    target = cfg.target_articles if cfg else 180

                    journals_data.append(
                        {
                            "id": str(j.id),
                            "title": j.title,
                            "issn_l": j.issn_l,
                            "domain": cfg.domain if cfg else "Open Access",
                            "target": target,
                            "normalized": j_norm,
                            "total_harvested": j_total,
                            "status": latest_job.status.value if latest_job else "NOT_STARTED",
                            "current_step": latest_job.current_step if latest_job else "IDLE",
                            "progress": latest_job.progress if latest_job else 0.0,
                            "job_id": str(latest_job.id) if latest_job else None,
                        }
                    )

                recent_articles_stmt = (
                    select(JobArticle).order_by(JobArticle.updated_at.desc()).limit(15)
                )
                recent_articles = [
                    {
                        "id": str(a.id),
                        "title": a.title,
                        "doi": a.doi,
                        "status": a.status.value,
                        "raw_storage_path": a.raw_storage_path,
                        "error_message": a.error_message,
                        "updated_at": a.updated_at.isoformat() if a.updated_at else None,
                    }
                    for a in db.scalars(recent_articles_stmt).all()
                ]

        return {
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

    return app


app = create_app()

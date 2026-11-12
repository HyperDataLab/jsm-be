"""
FastAPI Application Entrypoint - System Journal Miner (Hyperdatalab).
"""

import asyncio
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
        if settings.LOCAL_MODE:
            from app.pipeline.local_jobs import start_pending_jobs

            start_pending_jobs()
    except Exception as e:
        logger.warning(f"Database table check warning: {e}")
    yield
    if settings.LOCAL_MODE:
        from app.pipeline.local_jobs import stop

        stop()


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

    local_data_lock = asyncio.Lock()

    @app.middleware("http")
    async def serialize_local_data_operations(request, call_next):
        if settings.LOCAL_MODE:
            async with local_data_lock:
                return await call_next(request)
        return await call_next(request)

    # ── CORS Middleware ───────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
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
            "local_mode": settings.LOCAL_MODE,
            "version": "1.0.0",
        }

    # ── Live Monitoring Dashboard ────────────────────────────────
    @app.get(
        "/monitor",
        response_class=HTMLResponse,
        tags=["Monitoring"],
        summary="Dataset Seeder Live Monitor",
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
        import httpx
        from sqlalchemy import func, select

        from app.core.database import get_session_factory
        from app.modules.journals.models import (
            AnalysisJob,
            ArticleStatus,
            JobArticle,
            Journal,
            JournalConfiguration,
        )
        from app.pipeline.storage import storage_service

        db_factory = get_session_factory()
        with db_factory() as db:
            # GROBID status
            grobid_alive = False
            if not settings.LOCAL_MODE:
                try:
                    r = httpx.get(f"{settings.GROBID_URL}/api/isalive", timeout=1.5)
                    grobid_alive = r.status_code == 200
                except Exception:
                    pass

            # MinIO stats
            minio_count = 0
            minio_size_mb = 0.0
            try:
                if storage_service.use_minio:
                    prefix = f"{settings.minio_prefix}/"
                    objs = list(
                        storage_service.client.list_objects(
                            storage_service.bucket, prefix=prefix, recursive=True
                        )
                    )
                    minio_count = len(objs)
                    minio_size_mb = round(sum(o.size for o in objs) / (1024 * 1024), 2)
            except Exception:
                pass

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

            # 5 Target Journals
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

            # Recent articles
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
                    "minio_raw_files": minio_count,
                    "minio_size_mb": minio_size_mb,
                    "grobid_alive": grobid_alive,
                    "auto_cleanup_disabled": not settings.AUTO_CLEANUP_RAW_FILES,
                },
                "journals": journals_data,
                "recent_articles": recent_articles,
            }

    return app


app = create_app()

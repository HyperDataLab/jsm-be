"""
FastAPI Application Entrypoint - System Journal Miner (Hyperdatalab).
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from app.api.router import api_v1_router
from app.core.config import settings
from app.core.dependencies import require_runtime_token
from app.core.exceptions import register_exception_handlers

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.runtime_ready = False
    app.state.runtime_error = None
    try:
        from app.core.database import Base, get_engine
        from app.modules.student import models as _student_models  # noqa: F401
        from app.modules.users import models as _user_models  # noqa: F401
        from app.pipeline import queue_models as _queue_models  # noqa: F401

        profile = getattr(settings, "RUNTIME_PROFILE", "server")
        profile = getattr(profile, "value", profile)
        if str(profile).lower() == "desktop":
            from app.core.migrations import upgrade_database

            upgrade_database()
        else:
            # Keep the existing server development behavior until its migration
            # rollout is complete. Desktop always uses Alembic upgrade head.
            Base.metadata.create_all(bind=get_engine())
        app.state.runtime_ready = True
    except Exception as e:
        app.state.runtime_error = str(e)
        logger.exception("Runtime initialization failed; readiness remains false")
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
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Exception Handlers ────────────────────────────────────────
    register_exception_handlers(app)

    @app.middleware("http")
    async def desktop_runtime_auth(request, call_next):
        profile = getattr(settings, "RUNTIME_PROFILE", "server")
        is_desktop = getattr(profile, "value", profile) == "desktop"
        is_local_business_route = request.url.path.startswith(settings.API_V1_PREFIX)
        if is_desktop and is_local_business_route:
            try:
                require_runtime_token(request.headers.get(settings.RUNTIME_TOKEN_HEADER))
            except Exception as exc:
                from fastapi.responses import JSONResponse

                return JSONResponse(status_code=401, content={"detail": str(exc)})
        return await call_next(request)

    # ── API Routers ───────────────────────────────────────────────
    app.include_router(api_v1_router, prefix=settings.API_V1_PREFIX)

    # ── Health Check ──────────────────────────────────────────────
    @app.get("/health", tags=["Health"], summary="System Health Check")
    def health_check():
        payload = {
            # Liveness remains 200 for existing server deployments. The
            # supervisor uses /ready for the fail-closed readiness gate.
            "status": "ok",
            "system": "System Journal Miner",
            "organization": "Hyperdatalab",
            "environment": settings.ENVIRONMENT,
            "version": "1.0.0",
            "ready": app.state.runtime_ready,
        }
        if not app.state.runtime_ready:
            payload["error"] = app.state.runtime_error
        return payload

    @app.get("/ready", tags=["Health"], summary="Runtime readiness probe")
    def readiness_check():
        if not app.state.runtime_ready:
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "error": app.state.runtime_error},
            )
        return {"status": "ready", "profile": getattr(settings, "RUNTIME_PROFILE", "server")}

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

        db_factory = get_session_factory()
        with db_factory() as db:
            minio_count = 0
            minio_size_mb = 0.0
            grobid_alive = None
            profile = getattr(settings, "RUNTIME_PROFILE", "server")
            profile = getattr(profile, "value", profile)
            if str(profile).lower() != "desktop":
                from app.pipeline.storage import storage_service

                try:
                    r = httpx.get(f"{settings.GROBID_URL}/api/isalive", timeout=1.5)
                    grobid_alive = r.status_code == 200
                except Exception:
                    pass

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
                    "runtime_profile": getattr(settings, "RUNTIME_PROFILE", "server"),
                    "auto_cleanup_disabled": not settings.AUTO_CLEANUP_RAW_FILES,
                },
                "journals": journals_data,
                "recent_articles": recent_articles,
            }

    return app


app = create_app()

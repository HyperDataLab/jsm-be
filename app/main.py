"""
FastAPI Application Entrypoint - System Journal Miner (Hyperdatalab).
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_v1_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers


@asynccontextmanager
async def lifespan(app: FastAPI):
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

    return app


app = create_app()

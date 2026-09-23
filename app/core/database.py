"""
Database engine, session factory, and declarative base.

All modules import Base from here to register their ORM models.
The get_db() dependency yields a session per request.

Engine creation is deferred (lazy) so that tests can override
the DATABASE_URL or use an in-memory SQLite without triggering
a PostgreSQL driver import at module load time.
"""

from collections.abc import Generator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

# ── Lazy Engine ──────────────────────────────────────────────────
_engine: Engine | None = None


def get_engine() -> Engine:
    """Return the database engine, creating it on first call."""
    global _engine
    if _engine is None:
        _engine = create_engine(
            settings.DATABASE_URL,
            pool_pre_ping=True,
            pool_size=10,
            max_overflow=20,
            echo=settings.DEBUG,
        )
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return a sessionmaker bound to the current engine."""
    return sessionmaker(
        bind=get_engine(),
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )


# ── Declarative Base ─────────────────────────────────────────────
class Base(DeclarativeBase):
    """Base class for all ORM models."""

    pass


# ── Dependency ───────────────────────────────────────────────────
def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency that provides a database session per request.
    The session is automatically closed after the request completes.
    """
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()

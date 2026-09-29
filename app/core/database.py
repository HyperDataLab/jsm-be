"""
Database engine, session factory, and declarative base.

All modules import Base from here to register their ORM models.
The get_db() dependency yields a session per request.

Engine creation is deferred (lazy) so that tests can override
the DATABASE_URL or use an in-memory SQLite without triggering
a PostgreSQL driver import at module load time.
"""

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

# ── Lazy Engine ──────────────────────────────────────────────────
_engine: Engine | None = None


def build_engine_options(
    database_url: str,
    *,
    debug: bool = False,
    sqlite_timeout: float = 30.0,
) -> dict:
    """Build SQLAlchemy options appropriate for the URL's dialect."""
    url = make_url(database_url)
    options: dict = {"echo": debug}

    if url.get_backend_name() == "sqlite":
        options["connect_args"] = {
            "check_same_thread": False,
            "timeout": sqlite_timeout,
        }
        return options

    options.update(
        {
            "pool_pre_ping": True,
            "pool_size": 10,
            "max_overflow": 20,
        }
    )
    return options


def _ensure_sqlite_parent(database_url: str) -> None:
    """Create the parent directory for a file-backed SQLite URL."""
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite" or not url.database:
        return
    if url.database == ":memory:" or url.database.startswith("file:"):
        return

    database_path = Path(url.database).expanduser()
    if database_path.parent != Path("."):
        database_path.parent.mkdir(parents=True, exist_ok=True)


def _configure_sqlite_connection(dbapi_connection, _connection_record) -> None:
    """Enable SQLite safety/concurrency pragmas on each new connection."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.execute("PRAGMA journal_mode=WAL")
    finally:
        cursor.close()


def create_database_engine(
    database_url: str,
    *,
    debug: bool = False,
    sqlite_timeout: float = 30.0,
) -> Engine:
    """Create an engine with options selected for its database dialect."""
    options = build_engine_options(
        database_url,
        debug=debug,
        sqlite_timeout=sqlite_timeout,
    )
    if make_url(database_url).get_backend_name() == "sqlite":
        _ensure_sqlite_parent(database_url)

    engine = create_engine(database_url, **options)
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", _configure_sqlite_connection)
    return engine


def get_engine() -> Engine:
    """Return the database engine, creating it on first call."""
    global _engine
    if _engine is None:
        _engine = create_database_engine(
            settings.database_url,
            debug=settings.DEBUG,
            sqlite_timeout=settings.SQLITE_BUSY_TIMEOUT_MS / 1000,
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

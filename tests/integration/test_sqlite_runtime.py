"""Focused runtime-profile, SQLite engine, and Alembic compatibility tests."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.core.config import Settings, settings
from app.core.database import build_engine_options, create_database_engine
from app.core.paths import get_app_data_dir, get_sqlite_path, sqlite_url
from app.core.runtime_profile import RuntimeProfile


def test_desktop_profile_uses_user_local_sqlite_path(tmp_path: Path):
    local_appdata = tmp_path / "LocalAppData"
    app_data_dir = get_app_data_dir(
        env={"LOCALAPPDATA": str(local_appdata)},
        platform="win32",
    )
    database_path = get_sqlite_path(app_data_dir=app_data_dir)

    desktop_settings = Settings(
        _env_file=None,
        RUNTIME_PROFILE="DESKTOP",
        SQLITE_PATH=database_path,
    )

    assert desktop_settings.runtime_profile is RuntimeProfile.DESKTOP
    assert desktop_settings.sqlite_database_path == database_path
    assert desktop_settings.database_url == sqlite_url(database_path)
    assert desktop_settings.database_url.startswith("sqlite:///")


def test_runtime_profile_rejects_unknown_values():
    with pytest.raises(ValueError, match="Runtime profile"):
        Settings(_env_file=None, RUNTIME_PROFILE="mobile")


def test_engine_options_are_dialect_aware():
    sqlite_options = build_engine_options("sqlite:///:memory:")
    assert "pool_size" not in sqlite_options
    assert "max_overflow" not in sqlite_options
    assert sqlite_options["connect_args"]["check_same_thread"] is False

    postgres_options = build_engine_options(
        "postgresql+psycopg://postgres:postgres@localhost:5432/jsm_db"
    )
    assert postgres_options["pool_size"] == 10
    assert postgres_options["max_overflow"] == 20


def test_sqlite_engine_enables_required_connection_pragmas():
    engine = create_database_engine("sqlite:///:memory:")
    try:
        with engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
            assert connection.exec_driver_sql("PRAGMA busy_timeout").scalar() == 30_000
    finally:
        engine.dispose()


def test_alembic_env_imports_all_orm_model_modules():
    migration_env = Path(__file__).parents[2] / "migrations" / "env.py"
    source = migration_env.read_text(encoding="utf-8")

    for module in (
        "app.modules.journals.models",
        "app.modules.student.models",
        "app.modules.users.models",
    ):
        assert module in source


def test_alembic_upgrade_head_creates_required_sqlite_tables(tmp_path: Path, monkeypatch):
    database_path = tmp_path / "JSM" / "data" / "jsm.sqlite3"
    monkeypatch.setattr(settings, "RUNTIME_PROFILE", RuntimeProfile.DESKTOP)
    monkeypatch.setattr(settings, "SQLITE_PATH", database_path)

    repository_root = Path(__file__).parents[2]
    alembic_config = Config(str(repository_root / "alembic.ini"))
    alembic_config.set_main_option("script_location", str(repository_root / "migrations"))

    command.upgrade(alembic_config, "head")

    engine = create_database_engine(settings.database_url)
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()

    assert {
        "users",
        "manuscript_evaluations",
        "journals",
        "journal_configurations",
        "analysis_jobs",
        "job_articles",
    }.issubset(tables)

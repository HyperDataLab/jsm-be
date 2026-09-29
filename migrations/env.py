import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool
from sqlalchemy.engine import make_url

# Append application path
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# Import every ORM module before taking the metadata snapshot.  Keeping these
# imports here makes autogenerate and migration tests use the same registry.
import app.modules.journals.models as _journals_models  # noqa: F401
import app.modules.student.models as _student_models  # noqa: F401
import app.modules.users.models as _users_models  # noqa: F401
import app.pipeline.queue_models as _queue_models  # noqa: F401
from app.core.config import settings
from app.core.database import Base

# Alembic Config object
config = context.config

# Overwrite sqlalchemy.url with dynamic app settings
config.set_main_option("sqlalchemy.url", settings.database_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    database_url = config.get_main_option("sqlalchemy.url")
    url = make_url(database_url)
    if url.get_backend_name() == "sqlite" and url.database not in (None, ":memory:"):
        Path(url.database).expanduser().parent.mkdir(parents=True, exist_ok=True)

    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()
        # SQLite reports non-transactional DDL, but the revision row itself is
        # transactional. Commit explicitly so all revisions and the head marker
        # survive closing the connection on Windows.
        connection.commit()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

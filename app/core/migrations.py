"""Runtime Alembic bootstrap for API startup."""

from pathlib import Path

from alembic import command
from alembic.config import Config

from app.core.config import settings


def upgrade_database() -> None:
    """Upgrade the selected runtime database to the repository's head revision."""
    migrations_dir = Path(getattr(settings, "MIGRATIONS_DIR", "migrations"))
    if not migrations_dir.is_absolute():
        migrations_dir = Path(__file__).resolve().parents[2] / migrations_dir

    config = Config(str(migrations_dir.parent / "alembic.ini"))
    config.set_main_option("script_location", str(migrations_dir))
    command.upgrade(config, "head")

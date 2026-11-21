"""Small, backwards-compatible schema upgrades for per-user SQLite data."""

from sqlalchemy import inspect

from app.core.database import get_engine


_USER_COLUMNS = {
    "sso_sub": "VARCHAR(255)",
    "student_id": "VARCHAR(255)",
    "major": "VARCHAR(255)",
    "picture": "TEXT",
}


def migrate_local_schema() -> None:
    engine = get_engine()
    with engine.begin() as connection:
        tables = set(inspect(connection).get_table_names())
        if "users" not in tables:
            return

        existing = {column["name"] for column in inspect(connection).get_columns("users")}
        for name, sql_type in _USER_COLUMNS.items():
            if name not in existing:
                connection.exec_driver_sql(f'ALTER TABLE "users" ADD COLUMN "{name}" {sql_type}')
        connection.exec_driver_sql(
            'CREATE UNIQUE INDEX IF NOT EXISTS "ix_users_sso_sub" ON "users" ("sso_sub")'
        )

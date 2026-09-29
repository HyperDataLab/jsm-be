"""Create the PostgreSQL tables required by the backend."""

from app.db.postgres import init_database


if __name__ == "__main__":
    init_database()
    print("PostgreSQL tables are ready.")

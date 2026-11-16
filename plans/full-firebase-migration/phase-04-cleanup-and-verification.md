# Phase 4: PostgreSQL Decommissioning & Cleanup

## 1. Overview
Completely remove PostgreSQL engine configurations, Alembic migrations, SQL driver packages, and verify that the full backend operates on Firebase Firestore with 100% test coverage.

## 2. Tasks
1. **Remove SQL Database Core**:
   - Delete `app/core/database.py`.
   - In `app/main.py`, remove `Base.metadata.create_all(bind=get_engine())` from `lifespan`.
2. **Clean Environment & Configuration**:
   - Remove `DATABASE_URL`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_HOST`, `POSTGRES_PORT` from `app/core/config.py`, `.env`, and `.env.example`.
3. **Remove Migration Directory & Configuration**:
   - Delete `migrations/` directory and `alembic.ini`.
4. **Remove SQL Dependencies**:
   - Remove `sqlalchemy`, `psycopg2-binary`, and `alembic` from `requirements.txt` and `pyproject.toml`.
5. **Update Test Harness**:
   - Update `tests/conftest.py` to remove `engine`, `SessionLocal`, `override_get_db`, and SQLite database fixtures.
   - Ensure `mock_firestore` fixture is universally available for test suites.
6. **Full System Verification**:
   - Run full test suite: `pytest tests/ -v`.
   - Run health check and monitor endpoints.

## 3. Verification Command
```bash
pytest tests/ -v
```

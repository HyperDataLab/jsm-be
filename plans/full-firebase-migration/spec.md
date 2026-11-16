# Specification: Complete Firebase/Firestore Migration

## 1. Overview & Business Goal
The system is currently in a hybrid state where `app/db/repositories/` contains Firestore repository implementations, but routers, core dependencies, service layers, and the data pipeline still rely on SQLAlchemy ORM (`get_db`, `Session`, `Base`, and PostgreSQL models). 

The goal of this migration is to decommission PostgreSQL completely, standardizing all data access onto Google Cloud Firestore via singleton repositories (`app/db/repositories/*`), removing all SQL drivers and dependencies.

## 2. Target Architecture
* **Data Access Layer:** 100% Firestore Document-based via `app/db/repositories/` (`user_repo`, `journal_repo`, `job_repo`, `job_article_repo`, `evaluation_repo`, `journal_config_repo`).
* **Session Management:** Deprecate `Depends(get_db)` and `sqlalchemy.orm.Session`. Routers and services interact directly with repositories or injected repo dependencies.
* **Authentication & User Sync:** SSO token authentication in `app/core/dependencies.py` syncs users directly into Firestore `users` collection.
* **Pipeline Execution:** `app/pipeline/runner.py` and its stages (`fetcher`, `harvester`, `normalizer`, `parser`) update job states and article records in Firestore collections (`analysis_jobs`, `job_articles`).

## 3. Success Criteria & Invariants
1. Zero occurrences of `sqlalchemy`, `get_db`, `Session`, `alembic`, or `psycopg2` across the entire codebase.
2. All REST API endpoints (`/users`, `/journals`, `/student`, `/nlp`, `/rhetorical-moves`) work seamlessly with Firestore.
3. Full data pipeline stages run end-to-end against Firestore.
4. Pytest suite passes 100% with Firestore test fixtures/mocks.

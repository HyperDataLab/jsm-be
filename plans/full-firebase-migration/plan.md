# Master Plan: Complete Firebase/Firestore Migration

## 1. Overview & Phased Roadmap
This plan decomposes the full migration of the JSM backend from a hybrid PostgreSQL/Firestore architecture into a pure Firebase Firestore backend.

| Phase | Description | Key Modules Affected | Verification Gate |
|---|---|---|---|
| **Phase 1** | Core Dependencies & User Auth Migration | `app/core/dependencies.py`, `app/modules/users/*` | `pytest tests/unit/test_sso_auth_sync.py tests/integration/test_users_crud.py` |
| **Phase 2** | Journals & Student Evaluation Modules | `app/modules/journals/*`, `app/modules/student/*` | `pytest tests/integration/test_journals_api.py tests/unit/test_journal_recommendations.py` |
| **Phase 3** | Data Pipeline Migration | `app/pipeline/runner.py`, `app/pipeline/stages/*` | `pytest tests/unit/test_runner_chunked.py tests/unit/test_harvester.py` |
| **Phase 4** | PostgreSQL Decommissioning & Cleanup | `app/core/database.py`, `migrations/`, `requirements.txt` | `pytest tests/` (Zero SQL dependencies) |

---

## 2. Phase Summaries

### Phase 1: Core Dependencies & User Auth Migration
* Switch `get_current_user` in `app/core/dependencies.py` to use `user_repo` (`UserRepository`).
* Refactor `app/modules/users/router.py` to remove `Depends(get_db)` and use `user_repo`.
* Remove `app/modules/users/models.py`.
* Update User auth tests with Firestore mock client.

### Phase 2: Journals & Student Evaluation Modules
* Refactor `JournalService` and `JobService` in `app/modules/journals/services/` to use `journal_repo`, `job_repo`, `journal_config_repo`.
* Refactor `app/modules/journals/router.py` to remove `Depends(get_db)`.
* Refactor `app/modules/student/service.py` and `router.py` to use `evaluation_repo` and `journal_repo`.
* Remove `app/modules/journals/models.py` and `app/modules/student/models.py`.

### Phase 3: Data Pipeline Migration
* Refactor `app/pipeline/runner.py` to remove `get_session_factory()` and SQL session management.
* Refactor all pipeline stages (`FetcherStage`, `HarvesterStage`, `NormalizerStage`, `ParserStage`) to read/write articles via `job_article_repo` (`JobArticleRepository`).
* Update pipeline unit tests with Firestore mock fixtures.

### Phase 4: PostgreSQL Decommissioning & Cleanup
* Delete `app/core/database.py`.
* Remove `Base.metadata.create_all` from `app/main.py` lifespan.
* Remove `DATABASE_URL` and `POSTGRES_*` environment variables from `.env`, `.env.example`, and `app/core/config.py`.
* Delete `migrations/` folder and `alembic.ini`.
* Remove `sqlalchemy`, `psycopg2-binary`, and `alembic` from `requirements.txt` and `pyproject.toml`.
* Update `tests/conftest.py` to remove SQLite/SQLAlchemy session fixtures.
* Run full verification test suite.

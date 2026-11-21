# Phase 3: Data Pipeline Migration

## 1. Overview
Migrate data harvesting, fetching, parsing, normalizing, and orchestration runners from SQLAlchemy database sessions to Firestore repository collections (`analysis_jobs`, `job_articles`).

## 2. Tasks
1. **Refactor `app/pipeline/runner.py`**:
   - Remove `get_session_factory()` and `db: Session`.
   - Update job progress and status transitions via `job_repo.update_status()` and `job_repo.update()`.
2. **Refactor Pipeline Stages (`app/pipeline/stages/`)**:
   - `HarvesterStage`: Read OpenAlex API and save harvested records directly into Firestore `job_articles` via `job_article_repo.create_article()`.
   - `FetcherStage`: Query unprocessed articles with `job_article_repo.get_by_status()`, upload PDFs to storage, and update Firestore state to `FETCHED`.
   - `ParserStage`: Parse PDF content via microservice and update XML/markdown paths in Firestore.
   - `NormalizerStage`: Extract NLP structure, update article status to `NORMALIZED` in Firestore.
3. **Enhance `JobArticleRepository` in `app/db/repositories/job_article_repo.py`**:
   - Add batch update and count queries for pipeline stages.
4. **Update Pipeline Unit Tests**:
   - Update `tests/unit/test_runner_chunked.py`, `tests/unit/test_harvester.py`, `tests/unit/test_fetcher_concurrent.py`, `tests/unit/test_replenishment_runner.py`.

## 3. Verification Command
```bash
pytest tests/unit/test_runner_chunked.py tests/unit/test_harvester.py tests/unit/test_fetcher_concurrent.py tests/unit/test_replenishment_runner.py -v
```

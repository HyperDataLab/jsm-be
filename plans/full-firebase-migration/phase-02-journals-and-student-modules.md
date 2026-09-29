# Phase 2: Journals & Student Evaluation Modules

## 1. Overview
Migrate journal management, configurations, analysis job scheduling, and student manuscript evaluation services from SQLAlchemy to Firestore repositories (`journal_repo`, `job_repo`, `journal_config_repo`, `evaluation_repo`).

## 2. Tasks
1. **Refactor `app/modules/journals/services/journal_service.py`**:
   - Replace SQL `select(Journal)` queries with `journal_repo.get_by_openalex_id()`, `journal_repo.create()`, and `journal_repo.update()`.
   - Replace configuration CRUD with `journal_config_repo`.
2. **Refactor `app/modules/journals/services/job_service.py`**:
   - Replace `AnalysisJob` ORM queries with `job_repo.create_job()`, `job_repo.get_by_id()`, and `job_repo.list_by_journal()`.
3. **Refactor `app/modules/journals/router.py`**:
   - Remove `Depends(get_db)` from all endpoints.
4. **Refactor `app/modules/student/service.py` & `router.py`**:
   - Update evaluation persistence to use `evaluation_repo.create_evaluation()` and `evaluation_repo.list_user_evaluations()`.
   - Remove `Depends(get_db)` and SQLAlchemy dependencies from student routes.
5. **Decommission ORM Models**:
   - Delete `app/modules/journals/models.py` and `app/modules/student/models.py`.
6. **Update Test Cases**:
   - Update `tests/integration/test_journals_api.py`, `tests/unit/test_journal_recommendations.py`, `tests/unit/test_evaluation_history.py`.

## 3. Verification Command
```bash
pytest tests/integration/test_journals_api.py tests/unit/test_journal_recommendations.py tests/unit/test_evaluation_history.py -v
```

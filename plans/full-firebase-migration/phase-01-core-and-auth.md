# Phase 1: Core Dependencies & User Auth Migration

## 1. Overview
Migrate user authentication, role resolution, and user CRUD endpoints from PostgreSQL / SQLAlchemy to Firestore via `UserRepository`.

## 2. Tasks
1. **Refactor `app/core/dependencies.py`**:
   - Remove `from app.core.database import get_db` and `Session`.
   - Update `get_current_user` to fetch/upsert users via `user_repo.get_by_email()`, `user_repo.create_user()`, and `user_repo.update()`.
   - Update `require_admin` guard to operate on `FirestoreDocument` user representation.
2. **Refactor `app/modules/users/router.py`**:
   - Remove `Depends(get_db)` from all route signatures (`/me`, `/{user_id}`, `/{user_id}/role`, `/`).
   - Call `user_repo.list_all()`, `user_repo.get_by_id()`, `user_repo.create_user()`, `user_repo.update()`, and `user_repo.delete()`.
   - Ensure default admin user is checked and seeded in Firestore if collection is empty.
3. **Decommission `app/modules/users/models.py`**:
   - Remove SQLAlchemy model `User`.
4. **Update Test Cases**:
   - Update `tests/unit/test_sso_auth_sync.py` to mock Firestore client instead of SQLAlchemy session.
   - Update `tests/integration/test_users_crud.py` to test against Firestore mock.

## 3. Verification Command
```bash
pytest tests/unit/test_sso_auth_sync.py tests/integration/test_users_crud.py -v
```

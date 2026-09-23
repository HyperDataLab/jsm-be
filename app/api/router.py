"""
API v1 Router aggregating all module routers.

Prefix: /api/v1

When a new module is implemented, import its router and include it here:
Example:
    from app.modules.users.router import router as users_router
    api_v1_router.include_router(users_router)
"""

from fastapi import APIRouter

api_v1_router = APIRouter()

# ── Module Routers ───────────────────────────────────────────────
# Example registration:
# from app.modules.auth.router import router as auth_router
# from app.modules.users.router import router as users_router
# api_v1_router.include_router(auth_router)
# api_v1_router.include_router(users_router)

from app.modules.journals.router import router as journals_router
api_v1_router.include_router(journals_router)

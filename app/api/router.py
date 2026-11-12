"""
API v1 Router aggregating all module routers.

Prefix: /api/v1

When a new module is implemented, import its router and include it here:
Example:
    from app.modules.users.router import router as users_router
    api_v1_router.include_router(users_router)
"""

from fastapi import APIRouter

from app.modules.auth.router import router as auth_router
from app.modules.journals.router import router as journals_router
from app.modules.local_data.router import router as local_data_router
from app.modules.nlp.router import router as nlp_router
from app.modules.rhetorical_moves.router import router as rhetorical_moves_router
from app.modules.student.router import router as student_router
from app.modules.users.router import router as users_router

api_v1_router = APIRouter()

# ── Module Routers ───────────────────────────────────────────────
api_v1_router.include_router(nlp_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(journals_router)
api_v1_router.include_router(rhetorical_moves_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(student_router)
api_v1_router.include_router(local_data_router)

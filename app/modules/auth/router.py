from datetime import UTC

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import (
    fetch_online_sso_user_profile,
    get_token_from_header,
    sync_user_profile,
)
from app.core.security import create_local_session_token

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/local-session")
def create_desktop_session(
    token: str = Depends(get_token_from_header),
    db: Session = Depends(get_db),
):
    """Exchange a live Central SSO token for a seven-day local session."""
    if not settings.LOCAL_MODE:
        raise HTTPException(status_code=404, detail="Desktop sessions are disabled")

    profile = fetch_online_sso_user_profile(token)
    user = sync_user_profile(profile, db)
    local_token, expires_at = create_local_session_token(user)
    return {
        "data": {
            "access_token": local_token,
            "token_type": "bearer",
            "expires_at": expires_at.astimezone(UTC).isoformat(),
            "user": {
                "id": str(user.id),
                "email": user.email,
                "full_name": user.full_name,
                "role": user.role,
                "student_id": getattr(user, "student_id", None),
                "major": getattr(user, "major", None),
                "picture": getattr(user, "picture", None),
            },
        }
    }

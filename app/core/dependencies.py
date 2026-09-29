"""
Global FastAPI dependencies shared across all modules.

Includes Central SSO token verification, automatic user synchronization into
the database, role determination based on SSO group permissions (ADMIN vs USER),
and role-based access control (RBAC) dependencies.
"""

import logging
import secrets
from typing import Any

import httpx
from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import ForbiddenException, UnauthorizedException
from app.core.security import decode_token
from app.modules.users.models import User

logger = logging.getLogger(__name__)


def get_token_from_header(authorization: str = Header(...)) -> str:
    """
    Extract the Bearer token from the Authorization header.

    Args:
        authorization: The Authorization header value.

    Returns:
        The token string.

    Raises:
        UnauthorizedException: If the header is missing or malformed.
    """
    if not authorization.startswith("Bearer "):
        raise UnauthorizedException(detail="Invalid authorization header format")
    return authorization.removeprefix("Bearer ").strip()


def get_optional_token_from_header(authorization: str | None = Header(default=None)) -> str | None:
    """
    Extract Bearer token from Authorization header if present, otherwise returns None.
    """
    if not authorization or not authorization.startswith("Bearer "):
        return None
    return authorization.removeprefix("Bearer ").strip()


def fetch_sso_user_profile(token: str) -> dict[str, Any]:
    """
    Validate the SSO token with Central SSO userinfo endpoint.
    If the SSO server is reachable and recognizes the token, returns user profile.
    Development may use a locally signed token; unsigned JWT claims are never
    accepted as an identity source.
    """
    # 1. Try Central SSO userinfo endpoint if configured
    if settings.SSO_ISSUER_URL:
        userinfo_url = f"{settings.SSO_ISSUER_URL.rstrip('/')}/api/v1/oidc/userinfo"
        try:
            with httpx.Client(timeout=4.0) as client:
                res = client.get(
                    userinfo_url,
                    headers={"Authorization": f"Bearer {token}"},
                )
                if res.status_code == 200:
                    data = res.json()
                    if isinstance(data, dict):
                        return data
        except Exception as e:
            logger.debug(
                f"SSO endpoint call unreachable or error: {e}. Attempting signed fallback."
            )

    # 2. Try decoding token as JWT with local SECRET_KEY
    payload = decode_token(token)
    if payload:
        return payload

    raise UnauthorizedException(detail="Không thể xác thực token người dùng.")


def require_runtime_token(
    runtime_token: str | None = Header(default=None, alias="X-JSM-Runtime-Token"),
) -> None:
    """Authenticate the local supervisor session without mixing it with SSO."""
    profile = getattr(settings, "RUNTIME_PROFILE", "server")
    if getattr(profile, "value", profile) != "desktop":
        return
    expected = settings.LOCAL_RUNTIME_TOKEN
    if not expected or not runtime_token or not secrets.compare_digest(runtime_token, expected):
        raise UnauthorizedException(detail="Thiếu hoặc sai desktop runtime token.")


def resolve_role_from_sso(profile: dict[str, Any]) -> str:
    """
    Determine system role ('ADMIN' or 'USER') from SSO user profile,
    group permissions, or roles.
    """
    # Check explicit group permissions / roles
    raw_roles = (
        profile.get("roles")
        or profile.get("groups")
        or profile.get("permissions")
        or profile.get("role")
        or []
    )
    if isinstance(raw_roles, str):
        raw_roles = [raw_roles]

    normalized = [str(r).lower() for r in raw_roles]
    admin_keywords = {
        "admin",
        "administrator",
        "superadmin",
        "system-admin",
        "system_admin",
        "root",
    }

    for item in normalized:
        if any(keyword in item for keyword in admin_keywords):
            return "ADMIN"

    if profile.get("is_admin") is True or profile.get("isAdmin") is True:
        return "ADMIN"

    # Known admin accounts/domains
    email = str(profile.get("email") or "").lower()
    if email == "admin@jsm.edu.vn" or email.startswith("admin@") or email.startswith("admin."):
        return "ADMIN"

    return "USER"


def get_current_user(
    token: str = Depends(get_token_from_header),
    db: Session = Depends(get_db),
) -> User:
    """
    Authenticate the user via SSO token, synchronize user record to the
    database, update their role based on group permissions, and return the User model.
    """
    profile = fetch_sso_user_profile(token)

    email = profile.get("email")
    if not email:
        sub = profile.get("sub") or profile.get("id")
        if not sub:
            raise UnauthorizedException(detail="Token thiếu định danh người dùng (email hoặc sub).")
        email = f"{sub}@sso.user"

    email = str(email).strip().lower()
    full_name = (
        profile.get("name")
        or profile.get("full_name")
        or profile.get("preferred_username")
        or email.split("@")[0]
    )
    assigned_role = resolve_role_from_sso(profile)

    # Database query & sync
    user = db.query(User).filter(User.email == email).first()
    if not user:
        user = User(
            email=email,
            full_name=full_name,
            role=assigned_role,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    else:
        # Sync updated profile and group role if changed
        updated = False
        if full_name and user.full_name != full_name:
            user.full_name = full_name
            updated = True
        if user.role != assigned_role:
            user.role = assigned_role
            updated = True
        if updated:
            db.commit()
            db.refresh(user)

    if not user.is_active:
        raise ForbiddenException(detail="Tài khoản này đã bị vô hiệu hóa trong hệ thống.")

    return user


def get_optional_current_user(
    token: str | None = Depends(get_optional_token_from_header),
    db: Session = Depends(get_db),
) -> User | None:
    """
    Optional authentication: returns User if valid Bearer token provided, None otherwise.
    """
    if not token:
        return None
    try:
        profile = fetch_sso_user_profile(token)
        email = profile.get("email")
        if not email:
            sub = profile.get("sub") or profile.get("id")
            if not sub:
                return None
            email = f"{sub}@sso.user"

        email = str(email).strip().lower()
        full_name = (
            profile.get("name")
            or profile.get("full_name")
            or profile.get("preferred_username")
            or email.split("@")[0]
        )
        assigned_role = resolve_role_from_sso(profile)

        user = db.query(User).filter(User.email == email).first()
        if not user:
            user = User(
                email=email,
                full_name=full_name,
                role=assigned_role,
                is_active=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        else:
            updated = False
            if full_name and user.full_name != full_name:
                user.full_name = full_name
                updated = True
            if user.role != assigned_role:
                user.role = assigned_role
                updated = True
            if updated:
                db.commit()
                db.refresh(user)

        if not user.is_active:
            return None

        return user
    except Exception as e:
        logger.debug(f"Optional user auth failed: {e}")
        return None


def get_current_user_id(current_user: User = Depends(get_current_user)) -> str:
    """Extract current user ID from the authenticated user model."""
    return str(current_user.id)


def require_user(current_user: User = Depends(get_current_user)) -> User:
    """Ensure the user is authenticated and active."""
    return current_user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Ensure the user has ADMIN role."""
    if current_user.role.upper() != "ADMIN":
        raise ForbiddenException(
            detail="Yêu cầu quyền Quản trị viên (ADMIN) để thực hiện thao tác này."
        )
    return current_user

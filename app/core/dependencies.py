"""
Global FastAPI dependencies shared across all modules.

Includes Central SSO token verification, automatic user synchronization into
the database, role determination based on SSO group permissions (ADMIN vs USER),
and role-based access control (RBAC) dependencies.
"""

import logging
from typing import Any

import httpx
import jwt
from fastapi import Depends, Header

from app.core.config import settings
from app.core.exceptions import ForbiddenException, UnauthorizedException
from app.core.security import decode_token
from app.db.repositories.base import FirestoreDocument
from app.db.repositories.user_repo import user_repo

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
    Falls back to decoding token claims for development/mock/offline testing.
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
            logger.debug(f"SSO endpoint call unreachable or error: {e}. Attempting fallback.")

    # 2. Try decoding token as JWT with local SECRET_KEY
    payload = decode_token(token)
    if payload:
        return payload

    # 3. Fallback for testing/mock environments (decode unverified JWT claims)
    try:
        unverified = jwt.decode(token, options={"verify_signature": False})
        if "email" in unverified or "sub" in unverified:
            return unverified
    except Exception:
        pass

    raise UnauthorizedException(detail="Không thể xác thực token người dùng.")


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
) -> FirestoreDocument:
    """
    Authenticate the user via SSO token, synchronize user record to the
    database, update their role based on group permissions, and return the User document.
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
    user = user_repo.get_by_email(email)
    if not user:
        user = user_repo.create_user(
            email=email,
            full_name=full_name,
            role=assigned_role,
            is_active=True,
        )
    else:
        # Sync updated profile and group role if changed
        updated = False
        update_payload = {}
        if full_name and user.full_name != full_name:
            update_payload["full_name"] = full_name
            updated = True
        # Firestore is the source of truth for an existing account's system
        # role. SSO profiles that omit admin claims resolve to USER; do not let
        # that default silently demote an administrator assigned in Firestore.
        if assigned_role == "ADMIN" and str(user.role).upper() != "ADMIN":
            update_payload["role"] = assigned_role
            updated = True
        if updated:
            updated_user = user_repo.update(str(user.id), update_payload)
            if updated_user:
                user = updated_user

    if not user.is_active:
        raise ForbiddenException(detail="Tài khoản này đã bị vô hiệu hóa trong hệ thống.")

    return user


def get_optional_current_user(
    token: str | None = Depends(get_optional_token_from_header),
) -> FirestoreDocument | None:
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

        user = user_repo.get_by_email(email)
        if not user:
            user = user_repo.create_user(
                email=email,
                full_name=full_name,
                role=assigned_role,
                is_active=True,
            )
        else:
            updated = False
            update_payload = {}
            if full_name and user.full_name != full_name:
                update_payload["full_name"] = full_name
                updated = True
            # Match the required-auth path: an SSO profile without an admin
            # claim must not overwrite a role explicitly set in Firestore.
            if assigned_role == "ADMIN" and str(user.role).upper() != "ADMIN":
                update_payload["role"] = assigned_role
                updated = True
            if updated:
                updated_user = user_repo.update(str(user.id), update_payload)
                if updated_user:
                    user = updated_user

        if not user or not user.is_active:
            return None

        return user
    except Exception as e:
        logger.debug(f"Optional user auth failed: {e}")
        return None


def get_current_user_id(current_user: FirestoreDocument = Depends(get_current_user)) -> str:
    """Extract current user ID from the authenticated user model."""
    return str(current_user.id)


def require_user(current_user: FirestoreDocument = Depends(get_current_user)) -> FirestoreDocument:
    """Ensure the user is authenticated and active."""
    return current_user


def require_admin(current_user: FirestoreDocument = Depends(get_current_user)) -> FirestoreDocument:
    """Ensure the user has ADMIN role."""
    if str(current_user.role).upper() != "ADMIN":
        raise ForbiddenException(
            detail="Yêu cầu quyền Quản trị viên (ADMIN) để thực hiện thao tác này."
        )
    return current_user

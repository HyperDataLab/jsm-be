"""
Global FastAPI dependencies shared across all modules.

Includes Central SSO token verification, automatic user synchronization into
the database, role determination based on SSO group permissions (ADMIN vs USER),
and role-based access control (RBAC) dependencies.
"""

import logging
import time
from typing import Any

import httpx
import jwt
from fastapi import Depends, Header

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import ForbiddenException, UnauthorizedException
from app.core.security import decode_token
from app.db.repositories.base import FirestoreDocument
from app.db.repositories.user_repo import user_repo

logger = logging.getLogger(__name__)

# In-memory token cache: maps token -> (profile_dict, expire_timestamp)
_sso_profile_cache: dict[str, tuple[dict[str, Any], float]] = {}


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
    Caches valid profiles in-memory using settings.SSO_CACHE_TTL_SECONDS.
    Falls back to decoding token claims for development/mock/offline testing.
    """
    # A valid local desktop token is self-contained and must not call SSO.
    payload = decode_token(token)
    if payload and payload.get("token_use") == "local_session":
        return payload

    now = time.time()
    if token in _sso_profile_cache:
        cached_profile, expires_at = _sso_profile_cache[token]
        if now < expires_at:
            return cached_profile
        else:
            del _sso_profile_cache[token]

    # 1. Try Central SSO userinfo endpoint if configured
    if settings.SSO_ISSUER_URL:
        userinfo_url = f"{settings.SSO_ISSUER_URL.rstrip('/')}/oauth/userinfo"
        try:
            with httpx.Client(timeout=4.0) as client:
                res = client.get(
                    userinfo_url,
                    headers={"Authorization": f"Bearer {token}"},
                )
                if res.status_code == 200:
                    data = res.json()
                    if isinstance(data, dict):
                        _sso_profile_cache[token] = (data, now + settings.SSO_CACHE_TTL_SECONDS)
                        return data
        except Exception as e:
            logger.debug(f"SSO endpoint call unreachable or error: {e}. Attempting fallback.")

    # Desktop mode accepts only a locally signed session minted after SSO.
    if settings.LOCAL_MODE:
        raise UnauthorizedException(detail="Central SSO login is required while online.")

    # Development/test compatibility outside the installed desktop build.
    try:
        unverified = jwt.decode(token, options={"verify_signature": False})
        if "email" in unverified or "sub" in unverified:
            return unverified
    except Exception:
        pass

    raise UnauthorizedException(detail="Không thể xác thực token người dùng.")


def fetch_online_sso_user_profile(token: str) -> dict[str, Any]:
    """Validate a Central SSO token without accepting a cached local token."""
    now = time.time()
    if token in _sso_profile_cache:
        cached_profile, expires_at = _sso_profile_cache[token]
        if now < expires_at:
            return cached_profile
        else:
            del _sso_profile_cache[token]

    userinfo_url = f"{settings.SSO_ISSUER_URL.rstrip('/')}/oauth/userinfo"
    try:
        with httpx.Client(timeout=5.0) as client:
            response = client.get(userinfo_url, headers={"Authorization": f"Bearer {token}"})
        if response.status_code == 200 and isinstance(response.json(), dict):
            data = response.json()
            _sso_profile_cache[token] = (data, now + settings.SSO_CACHE_TTL_SECONDS)
            return data
    except Exception as exc:
        logger.info("Central SSO userinfo could not be reached: %s", exc)
    raise UnauthorizedException(detail="Central SSO login is required while online.")


def resolve_role_from_sso(profile: dict[str, Any]) -> str:
    """
    Determine system role ('ADMIN', 'LECTURER', 'STUDENT', or 'USER') from SSO user profile,
    group permissions, or roles.
    """
    # 1. HyperDataLab explicit role claim from hyperdatalab_profile scope
    explicit_role = profile.get("role")
    if explicit_role:
        role_str = str(explicit_role).strip().upper()
        if role_str in {"ADMIN", "LECTURER", "STUDENT"}:
            return role_str

    # 2. Check explicit group permissions / roles for Admin privilege
    raw_roles = (
        profile.get("roles")
        or profile.get("groups")
        or profile.get("permissions")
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


def sync_user_profile(profile: dict[str, Any], db: Any = None) -> FirestoreDocument:
    """Create or update the local mirror of a profile validated by Central SSO."""
    sso_sub = profile.get("sub") or profile.get("id")
    if sso_sub:
        sso_sub = str(sso_sub).strip()

    email = profile.get("email")
    if not email:
        if not sso_sub:
            raise UnauthorizedException(detail="Token thiếu định danh người dùng (email hoặc sub).")
        email = f"{sso_sub}@sso.user"

    email = str(email).strip().lower()
    full_name = (
        profile.get("name")
        or profile.get("full_name")
        or profile.get("preferred_username")
        or email.split("@")[0]
    )
    assigned_role = resolve_role_from_sso(profile)
    student_id = profile.get("student_id")
    major = profile.get("major")
    picture = profile.get("picture")

    # 1. Primary lookup by stable SSO subject UID
    user = None
    if sso_sub:
        user = user_repo.get_by_sso_sub(sso_sub)

    # 2. Fall back to email for existing accounts created prior to SSO sub migration
    if not user:
        user = user_repo.get_by_email(email)

    if not user:
        user = user_repo.create_user(
            email=email,
            full_name=full_name,
            role=assigned_role,
            is_active=True,
            sso_sub=sso_sub,
            student_id=student_id,
            major=major,
            picture=picture,
        )
    else:
        # Sync updated profile, claims, and role
        updated = False
        update_payload: dict[str, Any] = {}
        if full_name and user.full_name != full_name:
            update_payload["full_name"] = full_name
            updated = True
        if sso_sub and getattr(user, "sso_sub", None) != sso_sub:
            update_payload["sso_sub"] = sso_sub
            updated = True
        if student_id and getattr(user, "student_id", None) != student_id:
            update_payload["student_id"] = student_id
            updated = True
        if major and getattr(user, "major", None) != major:
            update_payload["major"] = major
            updated = True
        if picture and getattr(user, "picture", None) != picture:
            update_payload["picture"] = picture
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


def get_current_user(
    token: str = Depends(get_token_from_header),
) -> FirestoreDocument:
    """Validate the bearer token and synchronize its effective SSO role."""
    return sync_user_profile(fetch_sso_user_profile(token))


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
        return sync_user_profile(profile)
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

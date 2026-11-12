"""
Security utilities for password hashing and JWT token management.
"""

import secrets
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from jwt.exceptions import InvalidTokenError

from app.core.config import settings


def get_signing_secret() -> str:
    """Return a per-user signing key in desktop mode, preserving dev config."""
    if not settings.LOCAL_MODE:
        return settings.SECRET_KEY

    key_path = settings.local_data_dir / "security.key"
    try:
        return key_path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        key_path.parent.mkdir(parents=True, exist_ok=True)
        candidate = secrets.token_urlsafe(48)
        try:
            with key_path.open("x", encoding="utf-8") as key_file:
                key_file.write(candidate)
            return candidate
        except FileExistsError:
            return key_path.read_text(encoding="utf-8").strip()


# ── Password Hashing (Direct bcrypt, avoiding passlib compatibility bugs) ──
def hash_password(password: str) -> str:
    """Hash a plain-text password using bcrypt."""
    pwd_bytes = password.encode("utf-8")
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(pwd_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain-text password against its hash."""
    try:
        pwd_bytes = plain_password.encode("utf-8")
        hash_bytes = hashed_password.encode("utf-8")
        return bcrypt.checkpw(pwd_bytes, hash_bytes)
    except Exception:
        return False


# ── JWT Tokens ───────────────────────────────────────────────────
def create_access_token(subject: str, extra_claims: dict | None = None) -> str:
    """
    Create a short-lived JWT access token.

    Args:
        subject: The token subject (typically user ID).
        extra_claims: Additional claims to include in the token.
    """
    expire = datetime.now(UTC) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": str(subject), "exp": expire, "type": "access"}
    if extra_claims:
        payload.update(extra_claims)
    token = jwt.encode(payload, get_signing_secret(), algorithm=settings.ALGORITHM)
    return str(token.decode("utf-8") if isinstance(token, bytes) else token)


def create_refresh_token(subject: str) -> str:
    """
    Create a long-lived JWT refresh token.

    Args:
        subject: The token subject (typically user ID).
    """
    expire = datetime.now(UTC) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    payload = {"sub": str(subject), "exp": expire, "type": "refresh"}
    token = jwt.encode(payload, get_signing_secret(), algorithm=settings.ALGORITHM)
    return str(token.decode("utf-8") if isinstance(token, bytes) else token)


def create_local_session_token(user, expires_at: datetime | None = None) -> tuple[str, datetime]:
    """Issue a local-only bearer token after Central SSO verified the user."""
    expiry = expires_at or (datetime.now(UTC) + timedelta(days=settings.LOCAL_SESSION_DAYS))
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "name": user.full_name,
        "role": user.role,
        "roles": [user.role],
        "token_use": "local_session",
        "exp": expiry,
    }
    encoded = jwt.encode(payload, get_signing_secret(), algorithm=settings.ALGORITHM)
    token = encoded.decode("utf-8") if isinstance(encoded, bytes) else encoded
    return token, expiry


def decode_token(token: str) -> dict | None:
    """
    Decode and validate a JWT token.

    Returns:
        The token payload dict, or None if the token is invalid/expired.
    """
    try:
        payload = jwt.decode(token, get_signing_secret(), algorithms=[settings.ALGORITHM])
        return payload
    except InvalidTokenError:
        return None

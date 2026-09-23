"""
Global FastAPI dependencies shared across all modules.

Module-specific dependencies should live in their own dependencies.py files.
"""

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import UnauthorizedException
from app.core.security import decode_token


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
    return authorization.removeprefix("Bearer ")


def get_current_user_id(token: str = Depends(get_token_from_header)) -> str:
    """
    Decode the JWT token and extract the user ID.

    Returns:
        The user ID (sub claim) as a string.

    Raises:
        UnauthorizedException: If the token is invalid or expired.
    """
    payload = decode_token(token)
    if payload is None:
        raise UnauthorizedException(detail="Invalid or expired token")

    token_type = payload.get("type")
    if token_type != "access":
        raise UnauthorizedException(detail="Invalid token type")

    user_id: str | None = payload.get("sub")
    if user_id is None:
        raise UnauthorizedException(detail="Token payload missing subject")

    return user_id

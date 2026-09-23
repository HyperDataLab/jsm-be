"""
Unit tests for security utilities (password hashing and JWT tokens).
"""

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)


def test_password_hashing():
    raw_password = "SecretPassword123"
    hashed = hash_password(raw_password)

    assert hashed != raw_password
    assert verify_password(raw_password, hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_jwt_access_token():
    user_id = "12345678-1234-5678-1234-567812345678"
    token = create_access_token(
        subject=user_id, extra_claims={"role": "admin", "email": "test@example.com"}
    )

    decoded = decode_token(token)
    assert decoded is not None
    assert decoded.get("sub") == user_id
    assert decoded.get("role") == "admin"
    assert decoded.get("type") == "access"


def test_jwt_refresh_token():
    user_id = "12345678-1234-5678-1234-567812345678"
    token = create_refresh_token(subject=user_id)

    decoded = decode_token(token)
    assert decoded is not None
    assert decoded.get("sub") == user_id
    assert decoded.get("type") == "refresh"


def test_invalid_token():
    assert decode_token("invalid.token.structure") is None

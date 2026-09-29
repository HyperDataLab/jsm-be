from unittest.mock import patch

import pytest

from app.core.dependencies import (
    get_current_user,
    require_admin,
    resolve_role_from_sso,
)
from app.core.exceptions import ForbiddenException
from app.db.repositories.base import FirestoreDocument
from app.db.repositories.user_repo import user_repo


def test_resolve_role_admin_group():
    profile_admin_group = {"email": "user1@example.com", "groups": ["researcher", "admin"]}
    assert resolve_role_from_sso(profile_admin_group) == "ADMIN"

    profile_admin_roles = {"email": "user2@example.com", "roles": ["ADMIN"]}
    assert resolve_role_from_sso(profile_admin_roles) == "ADMIN"

    profile_admin_is_admin = {"email": "user3@example.com", "is_admin": True}
    assert resolve_role_from_sso(profile_admin_is_admin) == "ADMIN"

    profile_admin_email = {"email": "admin@jsm.edu.vn"}
    assert resolve_role_from_sso(profile_admin_email) == "ADMIN"


def test_resolve_role_user_group():
    profile_user = {"email": "student@example.com", "groups": ["student", "member"]}
    assert resolve_role_from_sso(profile_user) == "USER"

    profile_user_empty = {"email": "lecturer@example.com"}
    assert resolve_role_from_sso(profile_user_empty) == "USER"


def test_get_current_user_creates_new_user_in_db():
    mock_profile = {
        "sub": "sso-12345",
        "email": "new_scholar@lab.edu.vn",
        "name": "TS. Le Van C",
        "groups": ["member"],
    }

    with patch("app.core.dependencies.fetch_sso_user_profile", return_value=mock_profile):
        user = get_current_user(token="mock-token-xyz")
        assert user is not None
        assert user.email == "new_scholar@lab.edu.vn"
        assert user.full_name == "TS. Le Van C"
        assert user.role == "USER"
        assert user.is_active is True

        # Verify saved in Firestore
        db_user = user_repo.get_by_email("new_scholar@lab.edu.vn")
        assert db_user is not None
        assert db_user.id == user.id


def test_get_current_user_updates_existing_user():
    _ = user_repo.create_user(
        email="existing_user@lab.edu.vn",
        full_name="Old Name",
        role="USER",
        is_active=True,
    )

    mock_profile_updated = {
        "sub": "sso-999",
        "email": "existing_user@lab.edu.vn",
        "name": "Updated Name",
        "groups": ["admin"],  # upgraded to admin
    }

    with patch("app.core.dependencies.fetch_sso_user_profile", return_value=mock_profile_updated):
        user = get_current_user(token="mock-token-xyz")
        assert user.full_name == "Updated Name"
        assert user.role == "ADMIN"


def test_get_current_user_preserves_firestore_admin_when_sso_has_no_admin_claim():
    admin = user_repo.create_user(
        email="firestore_admin@example.com",
        full_name="Firestore Admin",
        role="ADMIN",
        is_active=True,
    )
    ordinary_sso_profile = {
        "sub": "sso-firestore-admin",
        "email": "firestore_admin@example.com",
        "name": "Firestore Admin",
        "groups": ["member"],
    }

    with patch(
        "app.core.dependencies.fetch_sso_user_profile",
        return_value=ordinary_sso_profile,
    ):
        current_user = get_current_user(token="mock-token-xyz")

    stored_user = user_repo.get_by_email("firestore_admin@example.com")
    assert current_user.id == admin.id
    assert current_user.role == "ADMIN"
    assert stored_user.role == "ADMIN"


def test_require_admin_guard():
    admin_user = FirestoreDocument(
        {"email": "adm@test.com", "full_name": "Adm", "role": "ADMIN", "is_active": True},
        doc_id="1",
    )
    normal_user = FirestoreDocument(
        {"email": "usr@test.com", "full_name": "Usr", "role": "USER", "is_active": True}, doc_id="2"
    )

    assert require_admin(current_user=admin_user) == admin_user

    with pytest.raises(ForbiddenException):
        require_admin(current_user=normal_user)

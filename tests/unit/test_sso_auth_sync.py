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
    assert resolve_role_from_sso(profile_admin_group) == "USER"

    profile_admin_roles = {"email": "user2@example.com", "roles": ["ADMIN"]}
    assert resolve_role_from_sso(profile_admin_roles) == "USER"

    profile_admin_is_admin = {"email": "user3@example.com", "is_admin": True}
    assert resolve_role_from_sso(profile_admin_is_admin) == "USER"

    profile_admin_email = {"email": "admin@jsm.edu.vn"}
    assert resolve_role_from_sso(profile_admin_email) == "USER"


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
        assert user.role == "USER"


def test_resolve_role_hyperdatalab_roles():
    assert resolve_role_from_sso({"role": "STUDENT"}) == "USER"
    assert resolve_role_from_sso({"role": "LECTURER"}) == "USER"
    assert resolve_role_from_sso({"role": "ADMIN"}) == "USER"


def test_get_current_user_with_hyperdatalab_sso_profile():
    mock_profile = {
        "sub": "rpr-usr-abc123",
        "email": "student1@fe.edu.vn",
        "name": "Nguyen Van A",
        "picture": "https://cdn.example.com/avatar.jpg",
        "role": "STUDENT",
        "student_id": "SE170001",
        "major": "Software Engineering",
    }

    with patch("app.core.dependencies.fetch_sso_user_profile", return_value=mock_profile):
        user = get_current_user(token="token-hpl-student")
        assert user is not None
        assert user.email == "student1@fe.edu.vn"
        assert user.full_name == "Nguyen Van A"
        assert user.role == "USER"
        assert getattr(user, "sso_sub", None) == "rpr-usr-abc123"
        assert getattr(user, "student_id", None) == "SE170001"
        assert getattr(user, "major", None) == "Software Engineering"
        assert getattr(user, "picture", None) == "https://cdn.example.com/avatar.jpg"

        # Verify lookup by sso_sub
        found = user_repo.get_by_sso_sub("rpr-usr-abc123")
        assert found is not None
        assert found.id == user.id


def test_require_admin_guard():
    active_admin = FirestoreDocument(
        {"email": "adm@test.com", "full_name": "Adm", "role": "ADMIN", "is_active": True},
        doc_id="1",
    )
    active_user = FirestoreDocument(
        {"email": "usr@test.com", "full_name": "Usr", "role": "USER", "is_active": True}, doc_id="2"
    )
    inactive_user = FirestoreDocument(
        {"email": "inact@test.com", "full_name": "Inact", "role": "USER", "is_active": False}, doc_id="3"
    )

    assert require_admin(current_user=active_admin) == active_admin
    assert require_admin(current_user=active_user) == active_user

    with pytest.raises(ForbiddenException):
        require_admin(current_user=inactive_user)

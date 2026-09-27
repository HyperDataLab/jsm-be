from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, require_admin
from app.modules.users.models import User


def test_users_crud_lifecycle_and_admin_protection(client: TestClient, db_session: Session):
    admin = User(email="admin@test.com", full_name="Admin", role="admin", is_active=True)
    db_session.add(admin)
    db_session.commit()
    db_session.refresh(admin)

    assert isinstance(client.app, FastAPI)
    client.app.dependency_overrides[get_current_user] = lambda: admin
    client.app.dependency_overrides[require_admin] = lambda: admin
    client.headers["Authorization"] = "Bearer test"

    # 1. List users and ensure seeded users exist
    res = client.get("/api/v1/users")
    assert res.status_code == 200
    data = res.json()["data"]
    assert len(data) >= 1

    # Find the admin user
    admin_user = next((u for u in data if u["role"] == "admin" and u["is_active"] is True), None)
    assert admin_user is not None
    admin_id = admin_user["id"]

    # 2. Create a test student user
    test_email = "test.student@lab.edu.vn"
    create_res = client.post(
        "/api/v1/users",
        json={
            "email": test_email,
            "full_name": "Test Student User",
            "role": "student",
            "password": "Password@123",
        },
    )
    assert create_res.status_code == 201
    created_user = create_res.json()["data"]
    user_id = created_user["id"]
    assert created_user["role"].lower() == "student"
    assert created_user["is_active"] is True

    # 3. Update role to lecturer
    patch_role_res = client.patch(
        f"/api/v1/users/{user_id}",
        json={"role": "lecturer"},
    )
    assert patch_role_res.status_code == 200
    assert patch_role_res.json()["data"]["role"].lower() == "lecturer"

    # 4. Update status to suspended (is_active = False)
    patch_status_res = client.patch(
        f"/api/v1/users/{user_id}",
        json={"is_active": False},
    )
    assert patch_status_res.status_code == 200
    assert patch_status_res.json()["data"]["is_active"] is False

    # 5. Admin safety protection: Attempting to deactivate the only active admin must fail with 400
    deactivate_admin_res = client.patch(
        f"/api/v1/users/{admin_id}",
        json={"is_active": False},
    )
    assert deactivate_admin_res.status_code == 400
    assert "Quản trị viên cuối cùng" in deactivate_admin_res.json()["detail"]

    # 6. Admin safety protection: Attempting to delete the only active admin must fail with 400
    delete_admin_res = client.delete(f"/api/v1/users/{admin_id}")
    assert delete_admin_res.status_code == 400
    assert "Quản trị viên cuối cùng" in delete_admin_res.json()["detail"]

    # 7. Delete the test user succeeds
    del_res = client.delete(f"/api/v1/users/{user_id}")
    assert del_res.status_code == 200

    # Verify user is gone
    get_res = client.get("/api/v1/users")
    emails = [u["email"] for u in get_res.json()["data"]]
    assert test_email not in emails

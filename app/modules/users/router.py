import hashlib
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.common.responses.response import SuccessResponse
from app.core.dependencies import get_current_user, require_admin
from app.db.repositories.base import FirestoreDocument
from app.db.repositories.user_repo import user_repo
from app.modules.users.schemas import UserCreate, UserResponse, UserUpdate

router = APIRouter(prefix="/users", tags=["User Management"])


def _hash_pw(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def _ensure_initial_users() -> None:
    users = user_repo.list_all()
    if not users:
        user_repo.create_user(
            email="admin@jsm.edu.vn",
            full_name="Quản trị viên Hệ thống",
            role="ADMIN",
            password_hash=_hash_pw("Admin@123"),
        )
        user_repo.create_user(
            email="an.nguyen@lab.edu.vn",
            full_name="PGS. TS. Nguyễn Văn An",
            role="USER",
            password_hash=_hash_pw("User@123"),
        )
        user_repo.create_user(
            email="bich.tran@lab.edu.vn",
            full_name="TS. Trần Thị Bích",
            role="USER",
            password_hash=_hash_pw("User@123"),
        )
        user_repo.create_user(
            email="nam.lh21@student.edu.vn",
            full_name="Lê Hoàng Nam",
            role="USER",
            password_hash=_hash_pw("User@123"),
        )


@router.get(
    "/me",
    response_model=SuccessResponse[UserResponse],
    summary="Get current logged in user information and role",
)
def get_me(
    current_user: FirestoreDocument = Depends(get_current_user),
):
    """
    Returns the currently authenticated user's profile and role.
    This also automatically synchronizes SSO profile with the database.
    """
    return SuccessResponse(data=current_user, message="Retrieved current user profile")


@router.get(
    "",
    response_model=SuccessResponse[list[UserResponse]],
    summary="List all registered users",
)
def list_users(
    role: Annotated[str | None, Query(description="Filter by role")] = None,
    current_user: FirestoreDocument = Depends(require_admin),
):
    _ensure_initial_users()
    users = user_repo.list_all()
    if role:
        users = [u for u in users if u.role == role]

    # Sort descending by created_at (simulate order_by)
    users.sort(key=lambda u: str(u.get("created_at", "")), reverse=True)
    return SuccessResponse(data=users, message="Retrieved users list")


@router.post(
    "",
    response_model=SuccessResponse[UserResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Create a new user account",
)
def create_user(
    req: UserCreate,
    current_user: FirestoreDocument = Depends(require_admin),
):
    existing = user_repo.get_by_email(req.email.lower())
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Email '{req.email}' đã được đăng ký trên hệ thống.",
        )
    user = user_repo.create_user(
        email=req.email.lower(),
        full_name=req.full_name,
        role=req.role.upper(),
        password_hash=_hash_pw(req.password),
    )
    return SuccessResponse(data=user, message="Tạo tài khoản thành công")


@router.patch(
    "/{user_id}",
    response_model=SuccessResponse[UserResponse],
    summary="Update user account details (role, status, full_name)",
)
def update_user(
    user_id: uuid.UUID,
    req: UserUpdate,
    current_user: FirestoreDocument = Depends(require_admin),
):
    user = user_repo.get_by_id(str(user_id))
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Người dùng không tồn tại.",
        )

    # Validate role if provided
    if req.role is not None:
        valid_roles = ["student", "lecturer", "admin", "user"]
        if req.role.lower() not in valid_roles:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Vai trò không hợp lệ: '{req.role}'. Phải là một trong {valid_roles}.",
            )

    # Admin safety guard: prevent deactivating or demoting the last active admin
    is_demoting_or_deactivating_admin = False
    if str(user.role).upper() == "ADMIN" and user.is_active:
        if req.is_active is False or (req.role is not None and req.role.upper() != "ADMIN"):
            is_demoting_or_deactivating_admin = True

    if is_demoting_or_deactivating_admin:
        all_users = user_repo.list_all()
        active_admins_count = len(
            [u for u in all_users if str(u.role).upper() == "ADMIN" and u.is_active]
        )
        if active_admins_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Không thể khóa hoặc hạ quyền Quản trị viên cuối cùng của hệ thống.",
            )

    # Apply updates
    payload: dict[str, Any] = {}
    if req.full_name is not None:
        payload["full_name"] = req.full_name
    if req.role is not None:
        payload["role"] = req.role.upper()
    if req.is_active is not None:
        payload["is_active"] = req.is_active

    if payload:
        user = user_repo.update(str(user_id), payload)

    return SuccessResponse(data=user, message="Cập nhật tài khoản thành công")


@router.delete(
    "/{user_id}",
    response_model=SuccessResponse[None],
    summary="Delete a user account",
)
def delete_user(
    user_id: uuid.UUID,
    current_user: FirestoreDocument = Depends(require_admin),
):
    user = user_repo.get_by_id(str(user_id))
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Người dùng không tồn tại.",
        )

    # Admin safety guard: prevent deleting the last active admin
    if str(user.role).upper() == "ADMIN" and user.is_active:
        all_users = user_repo.list_all()
        active_admins_count = len(
            [u for u in all_users if str(u.role).upper() == "ADMIN" and u.is_active]
        )
        if active_admins_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Không thể xóa tài khoản Quản trị viên cuối cùng của hệ thống.",
            )

    user_repo.delete(str(user_id))
    return SuccessResponse(data=None, message="Xóa tài khoản thành công")

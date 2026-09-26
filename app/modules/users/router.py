import hashlib
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.common.responses.response import SuccessResponse
from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.modules.users.models import User
from app.modules.users.schemas import UserCreate, UserResponse

router = APIRouter(prefix="/users", tags=["User Management"])


def _hash_pw(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def _ensure_initial_users(db: Session) -> None:
    count = db.query(User).count()
    if count == 0:
        initial = [
            User(
                email="admin@jsm.edu.vn",
                full_name="Quản trị viên Hệ thống",
                role="ADMIN",
                password_hash=_hash_pw("Admin@123"),
            ),
            User(
                email="an.nguyen@lab.edu.vn",
                full_name="PGS. TS. Nguyễn Văn An",
                role="USER",
                password_hash=_hash_pw("User@123"),
            ),
            User(
                email="bich.tran@lab.edu.vn",
                full_name="TS. Trần Thị Bích",
                role="USER",
                password_hash=_hash_pw("User@123"),
            ),
            User(
                email="nam.lh21@student.edu.vn",
                full_name="Lê Hoàng Nam",
                role="USER",
                password_hash=_hash_pw("User@123"),
            ),
        ]
        db.add_all(initial)
        db.commit()


@router.get(
    "/me",
    response_model=SuccessResponse[UserResponse],
    summary="Get current logged in user information and role",
)
def get_me(
    current_user: User = Depends(get_current_user),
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
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    _ensure_initial_users(db)
    query = db.query(User).order_by(User.created_at.desc())
    if role:
        query = query.filter(User.role == role)
    users = query.all()
    return SuccessResponse(data=users, message="Retrieved users list")


@router.post(
    "",
    response_model=SuccessResponse[UserResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Create a new user account",
)
def create_user(
    req: UserCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    existing = db.query(User).filter(User.email == req.email.lower()).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Email '{req.email}' đã được đăng ký trên hệ thống.",
        )
    user = User(
        email=req.email.lower(),
        full_name=req.full_name,
        role=req.role.upper(),
        password_hash=_hash_pw(req.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return SuccessResponse(data=user, message="Tạo tài khoản thành công")


@router.delete(
    "/{user_id}",
    response_model=SuccessResponse[None],
    summary="Delete a user account",
)
def delete_user(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Người dùng không tồn tại.",
        )
    db.delete(user)
    db.commit()
    return SuccessResponse(data=None, message="Xóa tài khoản thành công")

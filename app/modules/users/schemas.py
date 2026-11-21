import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserCreate(BaseModel):
    email: EmailStr = Field(..., description="Email address of the user")
    full_name: str = Field(..., min_length=2, max_length=255, description="Full name of user")
    role: str = Field("USER", description="Role: ADMIN or USER")
    password: str = Field(..., min_length=6, description="Plain text password")


class UserUpdate(BaseModel):
    full_name: str | None = Field(
        None, min_length=2, max_length=255, description="Updated full name"
    )
    role: str | None = Field(None, description="Role: student, lecturer, admin")
    is_active: bool | None = Field(None, description="Active status")


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime
    sso_sub: str | None = None
    student_id: str | None = None
    major: str | None = None
    picture: str | None = None

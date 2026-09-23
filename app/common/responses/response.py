"""
Standard API response wrappers.

Consistent response structure:
{
    "success": true,
    "data": ...,
    "message": "..."
}
"""

from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class SuccessResponse(BaseModel, Generic[T]):
    """Standard success response wrapper."""

    success: bool = Field(default=True)
    data: T
    message: str | None = None


class PaginationMeta(BaseModel):
    """Pagination metadata."""

    total_items: int
    total_pages: int
    current_page: int
    page_size: int
    has_next: bool
    has_previous: bool


class PaginatedResponse(BaseModel, Generic[T]):
    """Standard paginated response wrapper."""

    success: bool = Field(default=True)
    data: list[T]
    meta: PaginationMeta
    message: str | None = None

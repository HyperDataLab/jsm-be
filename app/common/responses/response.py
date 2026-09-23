"""
Standard API response wrappers.

Consistent response structure:
{
    "success": true,
    "data": ...,
    "message": "..."
}
"""

from pydantic import BaseModel, Field


class SuccessResponse[T](BaseModel):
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


class PaginatedResponse[T](BaseModel):
    """Standard paginated response wrapper."""

    success: bool = Field(default=True)
    data: list[T]
    meta: PaginationMeta
    message: str | None = None

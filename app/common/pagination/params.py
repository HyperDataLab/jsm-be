"""
Pagination dependencies and utilities for the API.
"""

from fastapi import Query
from pydantic import BaseModel


class PaginationParams(BaseModel):
    """Dependency model for pagination query parameters."""

    page: int = Query(1, ge=1, description="Page number")
    size: int = Query(20, ge=1, le=100, description="Items per page")

    @property
    def offset(self) -> int:
        """Calculate the database offset."""
        return (self.page - 1) * self.size

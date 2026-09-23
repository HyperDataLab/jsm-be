"""
Base Pydantic schemas.

Provides configuration like ORM mode (from_attributes=True) for
all response schemas to easily convert SQLAlchemy models to Pydantic objects.
"""

from pydantic import BaseModel, ConfigDict


class BaseSchema(BaseModel):
    """Base schema for all incoming requests and nested structures."""

    pass


class BaseResponse(BaseModel):
    """Base schema for all outgoing API responses."""

    model_config = ConfigDict(from_attributes=True)

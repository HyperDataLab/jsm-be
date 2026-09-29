"""Storage contracts shared by server and desktop runtime profiles."""

from typing import Protocol, runtime_checkable


@runtime_checkable
class ObjectStorage(Protocol):
    """Minimal object-storage contract used by the pipeline stages."""

    def upload_bytes(
        self, object_name: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        """Persist bytes and return a storage reference."""

    def get_bytes(self, object_name: str) -> bytes:
        """Read an object by its profile-neutral object name."""

    def delete_object(self, object_name: str) -> None:
        """Delete one object if it exists."""

    def delete_prefix(self, prefix: str) -> int:
        """Delete objects below a prefix and return the number removed."""

    def upload_staging_bytes(
        self, object_name: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        """Persist temporary source bytes in the staging namespace."""

    def get_staging_bytes(self, object_name: str) -> bytes:
        """Read temporary source bytes from the staging namespace."""

    def delete_staging_object(self, object_name: str) -> None:
        """Delete one temporary source object."""

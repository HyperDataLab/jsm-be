"""Profile-aware object storage with a backwards-compatible service facade."""

from __future__ import annotations

import io
import threading
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.pipeline.local_filesystem_storage import LocalFilesystemStorage
from app.pipeline.storage_interface import ObjectStorage

# Loaded only when a server-profile adapter is actually constructed. Keeping the name
# available also preserves the straightforward injection point used by existing tests.
Minio: Any = None


def _minio_class() -> Any:
    global Minio
    if Minio is None:
        from minio import Minio as MinioClient

        Minio = MinioClient
    return Minio


class MinioStorage(ObjectStorage):
    """Server-profile MinIO adapter with lazy bucket initialization.

    Constructing this adapter creates a MinIO client but performs no network request.
    Bucket discovery/creation is deferred until the first upload, which removes the
    import-time availability probe while retaining the old server behavior at use time.
    """

    def __init__(
        self,
        *,
        endpoint: str | None = None,
        bucket: str | None = None,
        access_key: str | None = None,
        secret_key: str | None = None,
        secure: bool | None = None,
        client: Any = None,
        local_root: str | Path | None = None,
    ) -> None:
        self.endpoint = endpoint or settings.MINIO_ENDPOINT
        self.bucket = bucket or getattr(settings, "MINIO_BUCKET_NAME", "jsm-articles")
        self.use_minio = True
        if client is None:
            client = _minio_class()(
                self.endpoint,
                access_key=access_key if access_key is not None else settings.MINIO_ACCESS_KEY,
                secret_key=secret_key if secret_key is not None else settings.MINIO_SECRET_KEY,
                secure=secure if secure is not None else settings.MINIO_SECURE,
            )
        self.client = client
        self._bucket_ready = False
        self._bucket_lock = threading.Lock()

        fallback_root = (
            Path(local_root).expanduser()
            if local_root is not None
            else settings.storage_dir / "server-fallback" / "raw"
        )
        self.local_root = str(fallback_root.resolve())
        self._fallback_storage: LocalFilesystemStorage | None = None

    def _ensure_bucket(self) -> None:
        if self._bucket_ready:
            return
        with self._bucket_lock:
            if self._bucket_ready:
                return
            if not self.client.bucket_exists(self.bucket):
                self.client.make_bucket(self.bucket)
            self._bucket_ready = True

    def _local_fallback(self) -> LocalFilesystemStorage:
        if self._fallback_storage is None:
            fallback_root = Path(self.local_root)
            self._fallback_storage = LocalFilesystemStorage(
                storage_root=fallback_root,
                staging_root=fallback_root / "staging",
                artifacts_root=fallback_root,
            )
        return self._fallback_storage

    def upload_bytes(
        self, object_name: str, data: bytes, content_type: str = "application/pdf"
    ) -> str:
        try:
            self._ensure_bucket()
            data_stream = io.BytesIO(data)
            self.client.put_object(
                self.bucket,
                object_name,
                data_stream,
                length=len(data),
                content_type=content_type,
            )
            return f"minio://{self.bucket}/{object_name}"
        except Exception as exc:
            # Preserve the existing server fallback behavior for a temporarily absent
            # MinIO service, but keep all fallback paths root-contained.
            print(f"[StorageService] MinIO upload error: {exc}, falling back to local disk")
            return self._local_fallback().upload_bytes(object_name, data, content_type)

    def get_bytes(self, object_name: str) -> bytes:
        try:
            response = self.client.get_object(self.bucket, object_name)
            try:
                return response.read()
            finally:
                close = getattr(response, "close", None)
                if close:
                    close()
                release = getattr(response, "release_conn", None)
                if release:
                    release()
        except Exception:
            fallback = Path(self.local_root)
            if not fallback.exists():
                raise
            return self._local_fallback().get_bytes(object_name)

    def delete_object(self, object_name: str) -> None:
        try:
            self.client.remove_object(self.bucket, object_name)
        except Exception as exc:
            print(f"[StorageService] Error deleting MinIO object {object_name}: {exc}")

        fallback = Path(self.local_root)
        if fallback.exists():
            self._local_fallback().delete_object(object_name)

    def delete_prefix(self, prefix: str) -> int:
        count = 0
        try:
            objects = list(self.client.list_objects(self.bucket, prefix=prefix, recursive=True))
            for obj in objects:
                self.client.remove_object(self.bucket, obj.object_name)
                count += 1
            print(f"[StorageService] Cleaned up {count} raw objects under prefix: {prefix}")
        except Exception as exc:
            print(f"[StorageService] Error cleaning prefix {prefix}: {exc}")
        return count

    # Server profile keeps temporary inputs in the same object store namespace.
    def upload_staging_bytes(
        self, object_name: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        return self.upload_bytes(object_name, data, content_type)

    def get_staging_bytes(self, object_name: str) -> bytes:
        return self.get_bytes(object_name)

    def delete_staging_object(self, object_name: str) -> None:
        self.delete_object(object_name)

    def sweep_staging(self, max_age_seconds: int = 24 * 60 * 60) -> int:
        del max_age_seconds
        return 0


def create_storage_service(
    profile: str | None = None,
    **storage_options: Any,
) -> ObjectStorage:
    """Create the adapter selected by the runtime profile.

    The server profile remains the default for existing deployments. Desktop callers
    select ``RUNTIME_PROFILE=desktop`` and can configure independent local roots.
    """

    configured_profile = profile or getattr(
        settings, "runtime_profile", getattr(settings, "RUNTIME_PROFILE", "server")
    )
    configured_profile = getattr(configured_profile, "value", configured_profile)
    selected_profile = str(configured_profile).strip().lower()
    if selected_profile == "desktop":
        return LocalFilesystemStorage(**storage_options)
    if selected_profile == "server":
        return MinioStorage(**storage_options)
    raise ValueError(f"Unsupported storage profile: {selected_profile!r}")


get_storage_service = create_storage_service


class StorageService(ObjectStorage):
    """Compatibility facade retained for callers that instantiate ``StorageService``."""

    def __init__(self, profile: str | None = None, **local_storage_options: Any) -> None:
        self._adapter = create_storage_service(profile, **local_storage_options)

    def upload_bytes(
        self, object_name: str, data: bytes, content_type: str = "application/pdf"
    ) -> str:
        return self._adapter.upload_bytes(object_name, data, content_type)

    def get_bytes(self, object_name: str) -> bytes:
        return self._adapter.get_bytes(object_name)

    def delete_object(self, object_name: str) -> None:
        self._adapter.delete_object(object_name)

    def delete_prefix(self, prefix: str) -> int:
        return self._adapter.delete_prefix(prefix)

    def upload_staging_bytes(
        self, object_name: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        return self._adapter.upload_staging_bytes(object_name, data, content_type)

    def get_staging_bytes(self, object_name: str) -> bytes:
        return self._adapter.get_staging_bytes(object_name)

    def delete_staging_object(self, object_name: str) -> None:
        self._adapter.delete_staging_object(object_name)

    def sweep_staging(self, max_age_seconds: int = 24 * 60 * 60) -> int:
        return int(self._adapter.sweep_staging(max_age_seconds))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._adapter, name)


class _LazyStorageService(ObjectStorage):
    """Lazy compatibility singleton so importing pipeline modules never probes MinIO."""

    def __init__(self) -> None:
        self._adapter: ObjectStorage | None = None

    def _get(self) -> ObjectStorage:
        if self._adapter is None:
            self._adapter = create_storage_service()
        return self._adapter

    def upload_bytes(
        self, object_name: str, data: bytes, content_type: str = "application/pdf"
    ) -> str:
        return self._get().upload_bytes(object_name, data, content_type)

    def get_bytes(self, object_name: str) -> bytes:
        return self._get().get_bytes(object_name)

    def delete_object(self, object_name: str) -> None:
        self._get().delete_object(object_name)

    def delete_prefix(self, prefix: str) -> int:
        return self._get().delete_prefix(prefix)

    def upload_staging_bytes(
        self, object_name: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        return self._get().upload_staging_bytes(object_name, data, content_type)

    def get_staging_bytes(self, object_name: str) -> bytes:
        return self._get().get_staging_bytes(object_name)

    def delete_staging_object(self, object_name: str) -> None:
        self._get().delete_staging_object(object_name)

    def sweep_staging(self, max_age_seconds: int = 24 * 60 * 60) -> int:
        return int(self._get().sweep_staging(max_age_seconds))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._get(), name)


storage_service = _LazyStorageService()

# Keep both spellings available to integrations that use the acronym in the class name.
MinIOStorage = MinioStorage

__all__ = [
    "LocalFilesystemStorage",
    "MinIOStorage",
    "MinioStorage",
    "ObjectStorage",
    "StorageService",
    "create_storage_service",
    "get_storage_service",
    "storage_service",
]

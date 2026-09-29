"""Safe local filesystem implementation of the object-storage contract."""

from __future__ import annotations

import os
import stat
import tempfile
import time
from pathlib import Path, PureWindowsPath
from typing import TYPE_CHECKING

from app.pipeline.storage_interface import ObjectStorage

if TYPE_CHECKING:
    from os import PathLike


class StoragePathError(ValueError):
    """Raised when an object name cannot be safely contained by a storage root."""


def _default_storage_root() -> Path:
    """Return a user-writable default without placing desktop data in the package tree."""

    # Resolve through Settings when available so APP_DATA_DIR (used by the
    # supervisor) controls storage as well as SQLite. The environment fallback
    # keeps this low-level module usable in isolation and in focused tests.
    try:
        from app.core.config import settings

        return settings.storage_dir
    except Exception:
        pass

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "JSM" / "storage"

    xdg_data_home = os.environ.get("XDG_DATA_HOME")
    if xdg_data_home:
        return Path(xdg_data_home) / "JSM" / "storage"

    return Path.home() / ".local" / "share" / "JSM" / "storage"


def _configured_path(value: str | PathLike[str] | None, base: Path) -> Path:
    if value is None or str(value).strip() == "":
        return base

    path = Path(value).expanduser()
    if not path.is_absolute():
        path = base / path
    return path


class LocalFilesystemStorage(ObjectStorage):
    """Store durable objects on disk while enforcing root containment.

    ``upload_bytes`` and the compatibility methods operate in ``artifacts_root``.
    ``staging_root`` is intentionally separate and exposed for later temporary-input
    lifecycle work; it is never used as a fallback for durable objects.
    """

    def __init__(
        self,
        storage_root: str | PathLike[str] | None = None,
        staging_root: str | PathLike[str] | None = None,
        artifacts_root: str | PathLike[str] | None = None,
        *,
        root: str | PathLike[str] | None = None,
    ) -> None:
        if storage_root is not None and root is not None:
            raise TypeError("Specify only one of storage_root and root")

        configured_storage_root = storage_root if storage_root is not None else root
        if configured_storage_root is None:
            configured_storage_root = getattr(self._settings(), "STORAGE_ROOT", None)
        storage_base = (
            Path(configured_storage_root).expanduser()
            if configured_storage_root
            else _default_storage_root()
        )
        self.storage_root = storage_base.resolve()

        configured_staging_root = staging_root
        if configured_staging_root is None:
            configured_staging_root = getattr(self._settings(), "STORAGE_STAGING_DIR", None)
        configured_artifacts_root = artifacts_root
        if configured_artifacts_root is None:
            configured_artifacts_root = getattr(self._settings(), "STORAGE_ARTIFACTS_DIR", None)

        self.staging_root = (
            _configured_path(configured_staging_root, self.storage_root)
            if configured_staging_root is not None
            else self.storage_root / "staging"
        ).resolve()
        self.artifacts_root = (
            _configured_path(configured_artifacts_root, self.storage_root)
            if configured_artifacts_root is not None
            else self.storage_root / "artifacts"
        ).resolve()

        for directory in (self.storage_root, self.staging_root, self.artifacts_root):
            directory.mkdir(parents=True, exist_ok=True)

        # Existing callers use local_root as the local equivalent of an object root.
        self.local_root = str(self.artifacts_root)
        self.use_minio = False

    @staticmethod
    def _settings():
        # Keep this module usable in focused tests without importing configuration until
        # a default path is actually needed.
        from app.core.config import settings

        return settings

    @staticmethod
    def _normalise_name(name: str, *, allow_empty: bool = False) -> Path:
        if not isinstance(name, str):
            raise StoragePathError("Object name must be a string")
        if "\x00" in name:
            raise StoragePathError("Object name contains a NUL byte")

        windows_name = PureWindowsPath(name)
        if windows_name.drive or windows_name.anchor:
            raise StoragePathError(f"Absolute or drive-qualified object name rejected: {name!r}")

        normalised = name.replace("\\", "/")
        parts = [part for part in normalised.split("/") if part not in ("", ".")]
        if not parts:
            if allow_empty:
                return Path()
            raise StoragePathError("Object name must not be empty")
        if any(part == ".." for part in parts):
            raise StoragePathError(f"Path traversal rejected: {name!r}")
        if any(":" in part for part in parts):
            raise StoragePathError(f"Reserved path syntax rejected: {name!r}")
        return Path(*parts)

    @staticmethod
    def _is_reparse_or_symlink(path: Path) -> bool:
        try:
            metadata = path.lstat()
        except FileNotFoundError:
            return False

        if stat.S_ISLNK(metadata.st_mode):
            return True
        file_attributes = getattr(metadata, "st_file_attributes", 0)
        return bool(file_attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))

    def _assert_no_reparse_components(self, root: Path, relative: Path) -> None:
        current = root
        for component in relative.parts:
            current /= component
            if self._is_reparse_or_symlink(current):
                raise StoragePathError(f"Reparse-point path component rejected: {current}")

    def _resolve(self, object_name: str, root: Path) -> Path:
        # References returned by this adapter are absolute paths. Accept them
        # only when they resolve inside the namespace root; all caller-provided
        # relative names still go through the strict Windows path checks below.
        raw_path = Path(object_name).expanduser() if isinstance(object_name, str) else None
        if raw_path is not None and raw_path.is_absolute():
            root = root.resolve()
            candidate = raw_path.resolve()
            try:
                candidate.relative_to(root)
            except ValueError as exc:
                raise StoragePathError(f"Object escapes storage root: {object_name!r}") from exc
            self._assert_no_reparse_components(root, candidate.relative_to(root))
            return candidate

        relative = self._normalise_name(object_name)
        root = root.resolve()
        candidate = (root / relative).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise StoragePathError(f"Object escapes storage root: {object_name!r}") from exc

        self._assert_no_reparse_components(root, relative)
        return candidate

    @classmethod
    def _resolve_staging_name(cls, object_name: str) -> Path:
        """Accept both namespace-qualified and staging-relative references."""
        relative = cls._normalise_name(object_name)
        if relative.parts and relative.parts[0].lower() == "staging":
            relative = Path(*relative.parts[1:])
            if not relative.parts:
                raise StoragePathError("Staging object name must not be empty")
        return relative

    def _write_atomic(self, destination: Path, data: bytes) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=destination.parent, prefix=f".{destination.name}.", delete=False
            ) as temporary:
                temporary_name = temporary.name
                temporary.write(data)
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_name, destination)
            temporary_name = None
        finally:
            if temporary_name:
                try:
                    os.unlink(temporary_name)
                except FileNotFoundError:
                    pass

    def upload_bytes(
        self, object_name: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        del content_type
        destination = self._resolve(object_name, self.artifacts_root)
        self._write_atomic(destination, bytes(data))
        return str(destination)

    def upload_staging_bytes(
        self, object_name: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        del content_type
        destination = self._resolve(
            self._resolve_staging_name(object_name).as_posix(), self.staging_root
        )
        self._write_atomic(destination, bytes(data))
        return str(destination)

    def get_bytes(self, object_name: str) -> bytes:
        source = self._resolve(object_name, self.artifacts_root)
        with source.open("rb") as stored:
            return stored.read()

    def get_staging_bytes(self, object_name: str) -> bytes:
        source = self._resolve(
            self._resolve_staging_name(object_name).as_posix(), self.staging_root
        )
        with source.open("rb") as stored:
            return stored.read()

    def delete_object(self, object_name: str) -> None:
        target = self._resolve(object_name, self.artifacts_root)
        try:
            target.unlink()
        except FileNotFoundError:
            return

    def delete_staging_object(self, object_name: str) -> None:
        target = self._resolve(
            self._resolve_staging_name(object_name).as_posix(), self.staging_root
        )
        try:
            target.unlink()
        except FileNotFoundError:
            return

    def delete_prefix(self, prefix: str) -> int:
        prefix_root = self._resolve(prefix, self.artifacts_root)
        if not prefix_root.exists():
            return 0
        if not prefix_root.is_dir():
            raise StoragePathError(f"Prefix is not a directory: {prefix!r}")

        deleted = 0
        for path in sorted(prefix_root.rglob("*"), reverse=True):
            if path.is_dir() and not path.is_symlink():
                try:
                    path.rmdir()
                except OSError:
                    pass
                continue

            relative = path.relative_to(self.artifacts_root)
            self._resolve(str(relative), self.artifacts_root)
            try:
                path.unlink()
            except FileNotFoundError:
                continue
            deleted += 1
        return deleted

    def sweep_staging(self, max_age_seconds: int = 24 * 60 * 60) -> int:
        """Remove only expired files from staging; durable artifacts are untouched."""
        cutoff = time.time() - max_age_seconds
        deleted = 0
        for path in self.staging_root.rglob("*"):
            if not path.is_file() or self._is_reparse_or_symlink(path):
                continue
            try:
                if path.stat().st_mtime >= cutoff:
                    continue
                self._resolve(str(path.relative_to(self.staging_root)), self.staging_root)
                path.unlink()
                deleted += 1
            except (FileNotFoundError, OSError, StoragePathError):
                continue
        return deleted


# Descriptive alias for callers that use the longer adapter name.
LocalFilesystemObjectStorage = LocalFilesystemStorage

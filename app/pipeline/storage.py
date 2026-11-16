import io
import os
import shutil

import httpx

from app.core.config import settings

try:
    import cloudinary
    import cloudinary.api
    import cloudinary.uploader
    import cloudinary.utils

    CLOUDINARY_AVAILABLE = True
except ImportError:
    CLOUDINARY_AVAILABLE = False


class StorageService:
    """Object storage service powered by Cloudinary with resilient local disk fallback.

    Handles raw scientific manuscripts (TEI-XML and PDF) using Cloudinary's
    raw asset storage (resource_type='raw'). Falls back to local disk storage
    under `storage/raw/` when Cloudinary credentials are not configured or offline.
    """

    def __init__(self):
        self.folder: str = settings.CLOUDINARY_FOLDER or "jsm-articles"
        self.bucket: str = self.folder  # Backward compatibility alias
        self.endpoint: str = "cloudinary"
        self.client = None
        self.use_cloudinary: bool = False

        if settings.LOCAL_MODE:
            self.base_storage_dir: str = str(settings.local_data_dir)
            self.local_root: str = str(settings.local_data_dir / "raw")
        else:
            self.base_storage_dir: str = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "storage"
            )
            self.local_root: str = os.path.join(self.base_storage_dir, "raw")
        os.makedirs(self.local_root, exist_ok=True)

        if not settings.LOCAL_MODE and CLOUDINARY_AVAILABLE and settings.is_cloudinary_configured:
            try:
                cloudinary.config(
                    cloud_name=settings.CLOUDINARY_CLOUD_NAME,
                    api_key=settings.CLOUDINARY_API_KEY,
                    api_secret=settings.CLOUDINARY_API_SECRET,
                    secure=settings.CLOUDINARY_SECURE,
                )
                self.use_cloudinary = True
                print(
                    f"[StorageService] Cloudinary configured successfully (folder: {self.folder})."
                )
            except Exception as e:
                print(f"[StorageService] Cloudinary init error ({e}), using local disk fallback.")
                self.use_cloudinary = False
        else:
            print(
                "[StorageService] Cloudinary not configured or local mode, using local disk fallback."
            )

    @property
    def use_minio(self) -> bool:
        """Backward compatibility alias for code checking object storage status."""
        return self.use_cloudinary

    @use_minio.setter
    def use_minio(self, val: bool) -> None:
        self.use_cloudinary = val

    def _format_public_id(self, object_name: str) -> str:
        """Ensure clean Cloudinary public_id under the configured folder."""
        clean_name = object_name.strip("/\\").replace("\\", "/")
        if self.folder and not clean_name.startswith(f"{self.folder}/"):
            return f"{self.folder}/{clean_name}"
        return clean_name

    def _local_path(self, object_name: str) -> str:
        """Resolve a consistent local file path for fallback storage."""
        clean_name = object_name.strip("/\\").replace("/", os.sep).replace("\\", os.sep)
        if clean_name == "raw" or clean_name.startswith(f"raw{os.sep}"):
            return os.path.join(self.base_storage_dir, clean_name)
        return os.path.join(self.local_root, clean_name)

    def upload_bytes(
        self, object_name: str, data: bytes, content_type: str = "application/xml"
    ) -> str:
        """Upload raw file bytes to Cloudinary (or local disk fallback)."""
        if self.use_cloudinary:
            try:
                public_id = self._format_public_id(object_name)
                result = cloudinary.uploader.upload(
                    io.BytesIO(data),
                    public_id=public_id,
                    resource_type="raw",
                    overwrite=True,
                    invalidate=True,
                )
                secure_url = result.get("secure_url") or result.get("url")
                if secure_url:
                    return secure_url
                return f"cloudinary://{public_id}"
            except Exception as e:
                print(f"[StorageService] Cloudinary upload error: {e}")
                raise RuntimeError(f"Cloudinary upload failed: {e}") from e

        # Local disk fallback
        local_path = self._local_path(object_name)
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        with open(local_path, "wb") as f:
            f.write(data)
        return local_path

    def get_bytes(self, object_name: str) -> bytes:
        """Retrieve raw file bytes from Cloudinary, direct URL, or local disk fallback."""
        # 1. Direct HTTP/HTTPS URL
        if object_name.startswith("http://") or object_name.startswith("https://"):
            try:
                resp = httpx.get(object_name, follow_redirects=True, timeout=30.0)
                if resp.status_code == 200:
                    return resp.content
            except Exception as e:
                print(f"[StorageService] Direct URL download failed for {object_name}: {e}")

        # 2. Local Disk Storage
        local_path = self._local_path(object_name)
        if os.path.exists(local_path):
            with open(local_path, "rb") as f:
                return f.read()

        # 3. Cloudinary Raw Asset
        if self.use_cloudinary:
            try:
                public_id = self._format_public_id(object_name)
                url, _ = cloudinary.utils.cloudinary_url(
                    public_id,
                    resource_type="raw",
                    secure=settings.CLOUDINARY_SECURE,
                )
                resp = httpx.get(url, follow_redirects=True, timeout=30.0)
                if resp.status_code == 200:
                    return resp.content
            except Exception as e:
                print(f"[StorageService] Cloudinary download error for {object_name}: {e}")

            # Try raw URL without folder prefix if already included
            try:
                clean_name = object_name.strip("/\\").replace("\\", "/")
                url2, _ = cloudinary.utils.cloudinary_url(
                    clean_name,
                    resource_type="raw",
                    secure=settings.CLOUDINARY_SECURE,
                )
                resp2 = httpx.get(url2, follow_redirects=True, timeout=30.0)
                if resp2.status_code == 200:
                    return resp2.content
            except Exception as e:
                print(f"[StorageService] Cloudinary get_bytes error for {object_name}: {e}")

        raise FileNotFoundError(
            f"Storage object '{object_name}' not found on local disk or Cloudinary."
        )

    def delete_object(self, object_name: str) -> None:
        """Delete a raw asset from Cloudinary and local disk."""
        if self.use_cloudinary:
            public_id = self._format_public_id(object_name)
            try:
                cloudinary.uploader.destroy(public_id, resource_type="raw", invalidate=True)
            except Exception as e:
                print(f"[StorageService] Error deleting Cloudinary object {public_id}: {e}")

        local_path = self._local_path(object_name)
        if os.path.exists(local_path):
            try:
                os.remove(local_path)
            except Exception:
                pass

    def delete_prefix(self, prefix: str) -> int:
        """Delete all raw assets under a given prefix from Cloudinary and local disk."""
        count = 0
        clean_prefix = prefix.strip("/\\").replace("\\", "/")

        if self.use_cloudinary:
            cloud_prefix = (
                f"{self.folder}/{clean_prefix}"
                if self.folder and not clean_prefix.startswith(f"{self.folder}/")
                else clean_prefix
            )
            try:
                res = cloudinary.api.delete_resources_by_prefix(cloud_prefix, resource_type="raw")
                deleted = res.get("deleted", {})
                count += len(deleted)
                print(
                    f"[StorageService] Cleaned up {count} raw objects under Cloudinary prefix: {cloud_prefix}"
                )
            except Exception as e:
                print(f"[StorageService] Error cleaning Cloudinary prefix {cloud_prefix}: {e}")

        # Local directory cleanup
        local_dir = self._local_path(clean_prefix)
        if os.path.exists(local_dir):
            if os.path.isdir(local_dir):
                try:
                    for _, _, files in os.walk(local_dir):
                        if not self.use_cloudinary:
                            count += len(files)
                    shutil.rmtree(local_dir)
                except Exception as e:
                    print(f"[StorageService] Error cleaning local directory {local_dir}: {e}")
            elif os.path.isfile(local_dir):
                try:
                    os.remove(local_dir)
                    if not self.use_cloudinary:
                        count += 1
                except Exception:
                    pass

        return count

    def get_stats(self, prefix: str = "raw/") -> tuple[int, float]:
        """Return (file_count, total_size_mb) from Cloudinary or local disk fallback."""
        clean_prefix = prefix.strip("/\\").replace("\\", "/")

        if self.use_cloudinary:
            cloud_prefix = (
                f"{self.folder}/{clean_prefix}"
                if self.folder and not clean_prefix.startswith(f"{self.folder}/")
                else clean_prefix
            )
            try:
                res = cloudinary.api.resources(
                    type="upload",
                    resource_type="raw",
                    prefix=cloud_prefix,
                    max_results=500,
                )
                resources = res.get("resources", [])
                count = len(resources)
                total_bytes = sum(r.get("bytes", 0) for r in resources)
                size_mb = round(total_bytes / (1024 * 1024), 2)
                return count, size_mb
            except Exception as e:
                print(f"[StorageService] Cloudinary get_stats error: {e}")

        # Local disk stats fallback
        try:
            target_dir = self._local_path(clean_prefix)
            if not os.path.exists(target_dir) and os.path.exists(self.local_root):
                target_dir = self.local_root
            count = 0
            total_bytes = 0
            if os.path.exists(target_dir):
                for root, _, files in os.walk(target_dir):
                    for f in files:
                        fp = os.path.join(root, f)
                        if os.path.isfile(fp):
                            count += 1
                            total_bytes += os.path.getsize(fp)
            size_mb = round(total_bytes / (1024 * 1024), 2)
            return count, size_mb
        except Exception:
            return 0, 0.0


storage_service = StorageService()

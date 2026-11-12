import io
import os
from pathlib import Path

from minio import Minio

from app.core.config import settings


class StorageService:
    def __init__(self):
        self.endpoint = settings.MINIO_ENDPOINT
        self.bucket = getattr(settings, "MINIO_BUCKET_NAME", "jsm-articles")
        self.use_minio = not settings.LOCAL_MODE
        self.local_root = str(
            settings.local_data_dir / "raw"
            if settings.LOCAL_MODE
            else Path(__file__).resolve().parents[2] / "storage" / "raw"
        )
        os.makedirs(self.local_root, exist_ok=True)
        if settings.LOCAL_MODE:
            self.client = None
            return
        try:
            self.client = Minio(
                self.endpoint,
                access_key=settings.MINIO_ACCESS_KEY,
                secret_key=settings.MINIO_SECRET_KEY,
                secure=settings.MINIO_SECURE,
            )
            # Ensure bucket exists
            if not self.client.bucket_exists(self.bucket):
                self.client.make_bucket(self.bucket)
        except Exception as e:
            # Fallback to local storage if MinIO is not yet reachable
            print(f"[StorageService] MinIO unavailable ({e}), using local disk fallback.")
            self.use_minio = False
            self.local_root = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "storage", "raw"
            )
            os.makedirs(self.local_root, exist_ok=True)

    def upload_bytes(
        self, object_name: str, data: bytes, content_type: str = "application/pdf"
    ) -> str:
        if self.use_minio:
            try:
                data_stream = io.BytesIO(data)
                self.client.put_object(
                    self.bucket,
                    object_name,
                    data_stream,
                    length=len(data),
                    content_type=content_type,
                )
                return f"minio://{self.bucket}/{object_name}"
            except Exception as e:
                print(f"[StorageService] MinIO upload error: {e}, falling back to local disk")

        # Local disk fallback
        local_path = self._local_path(object_name)
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        with open(local_path, "wb") as f:
            f.write(data)
        return local_path

    def get_bytes(self, object_name: str) -> bytes:
        if self.use_minio:
            try:
                response = self.client.get_object(self.bucket, object_name)
                return response.read()
            except Exception:
                pass

        # Local disk fallback
        local_path = self._local_path(object_name)
        with open(local_path, "rb") as f:
            return f.read()

    def delete_object(self, object_name: str) -> None:
        if self.use_minio:
            try:
                self.client.remove_object(self.bucket, object_name)
            except Exception as e:
                print(f"[StorageService] Error deleting MinIO object {object_name}: {e}")
        if hasattr(self, "local_root"):
            local_path = self._local_path(object_name)
            if os.path.exists(local_path):
                try:
                    os.remove(local_path)
                except Exception:
                    pass

    def delete_prefix(self, prefix: str) -> int:
        count = 0
        if self.use_minio:
            try:
                objects = list(self.client.list_objects(self.bucket, prefix=prefix, recursive=True))
                for obj in objects:
                    self.client.remove_object(self.bucket, obj.object_name)
                    count += 1
                print(f"[StorageService] Cleaned up {count} raw objects under prefix: {prefix}")
            except Exception as e:
                print(f"[StorageService] Error cleaning prefix {prefix}: {e}")
        return count

    def _local_path(self, object_name: str) -> str:
        root = Path(self.local_root).resolve()
        path = (root / object_name.replace("\\", "/")).resolve()
        if path != root and root not in path.parents:
            raise ValueError("Storage object path escapes the local data directory")
        return str(path)


storage_service = StorageService()

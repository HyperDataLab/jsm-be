import os
import shutil
import tempfile
from unittest.mock import MagicMock, patch

import pytest

from app.pipeline.storage import CLOUDINARY_AVAILABLE, StorageService


@pytest.fixture
def temp_storage():
    """Create a temporary local directory for StorageService tests."""
    temp_dir = tempfile.mkdtemp()
    raw_dir = os.path.join(temp_dir, "raw")
    os.makedirs(raw_dir, exist_ok=True)

    with (
        patch("app.pipeline.storage.settings.CLOUDINARY_CLOUD_NAME", None),
        patch("app.pipeline.storage.settings.CLOUDINARY_API_KEY", None),
        patch("app.pipeline.storage.settings.CLOUDINARY_API_SECRET", None),
    ):
        svc = StorageService()
        svc.base_storage_dir = temp_dir
        svc.local_root = raw_dir
        yield svc

    shutil.rmtree(temp_dir, ignore_errors=True)


def test_storage_service_local_fallback_lifecycle(temp_storage: StorageService):
    svc = temp_storage
    assert not svc.use_cloudinary
    assert not svc.use_minio  # Backward-compatible alias

    # 1. Upload bytes
    sample_content = b"<TEI>Test XML Content</TEI>"
    obj_name = "raw/journal-123/article-456.xml"
    path = svc.upload_bytes(obj_name, sample_content, content_type="application/xml")
    assert os.path.exists(path)

    # 2. Retrieve bytes
    fetched = svc.get_bytes(obj_name)
    assert fetched == sample_content

    # 3. Get stats
    count, size_mb = svc.get_stats("raw/")
    assert count == 1
    assert size_mb >= 0.0

    # 4. Delete object
    svc.delete_object(obj_name)
    assert not os.path.exists(path)
    with pytest.raises(FileNotFoundError):
        svc.get_bytes(obj_name)


def test_storage_service_delete_prefix_local(temp_storage: StorageService):
    svc = temp_storage
    journal_prefix = "raw/journal-789"
    svc.upload_bytes(f"{journal_prefix}/art1.xml", b"<art1/>")
    svc.upload_bytes(f"{journal_prefix}/art2.xml", b"<art2/>")

    count = svc.delete_prefix(f"{journal_prefix}/")
    assert count == 2


@pytest.mark.skipif(not CLOUDINARY_AVAILABLE, reason="cloudinary package not installed")
def test_storage_service_cloudinary_upload():
    mock_uploader = MagicMock()
    mock_uploader.upload.return_value = {
        "secure_url": "https://res.cloudinary.com/demo/raw/upload/v1/jsm-articles/raw/j1/a1.xml",
        "public_id": "jsm-articles/raw/j1/a1.xml",
        "bytes": 500,
    }

    with (
        patch("app.pipeline.storage.settings.CLOUDINARY_CLOUD_NAME", "demo"),
        patch("app.pipeline.storage.settings.CLOUDINARY_API_KEY", "key123"),
        patch("app.pipeline.storage.settings.CLOUDINARY_API_SECRET", "secret456"),
        patch("app.pipeline.storage.cloudinary.uploader", mock_uploader),
    ):
        svc = StorageService()
        assert svc.use_cloudinary is True
        assert svc.use_minio is True  # Alias matches use_cloudinary

        url = svc.upload_bytes("raw/j1/a1.xml", b"<xml>Cloudinary</xml>")
        assert url == "https://res.cloudinary.com/demo/raw/upload/v1/jsm-articles/raw/j1/a1.xml"
        mock_uploader.upload.assert_called_once()
        _, kwargs = mock_uploader.upload.call_args
        assert kwargs["resource_type"] == "raw"
        assert kwargs["public_id"] == "jsm-articles/raw/j1/a1.xml"


@pytest.mark.skipif(not CLOUDINARY_AVAILABLE, reason="cloudinary package not installed")
def test_storage_service_cloudinary_destroy_and_prefix():
    mock_uploader = MagicMock()
    mock_api = MagicMock()
    mock_api.delete_resources_by_prefix.return_value = {
        "deleted": {
            "jsm-articles/raw/j1/a1.xml": "deleted",
            "jsm-articles/raw/j1/a2.xml": "deleted",
        }
    }
    mock_api.resources.return_value = {
        "resources": [
            {"bytes": 1024 * 1024, "public_id": "jsm-articles/raw/j1/a1.xml"},
        ]
    }

    with (
        patch("app.pipeline.storage.settings.CLOUDINARY_CLOUD_NAME", "demo"),
        patch("app.pipeline.storage.settings.CLOUDINARY_API_KEY", "key123"),
        patch("app.pipeline.storage.settings.CLOUDINARY_API_SECRET", "secret456"),
        patch("app.pipeline.storage.cloudinary.uploader", mock_uploader),
        patch("app.pipeline.storage.cloudinary.api", mock_api),
    ):
        svc = StorageService()

        # Delete single object
        svc.delete_object("raw/j1/a1.xml")
        mock_uploader.destroy.assert_called_once_with(
            "jsm-articles/raw/j1/a1.xml", resource_type="raw", invalidate=True
        )

        # Delete prefix
        cleaned = svc.delete_prefix("raw/j1/")
        assert cleaned == 2
        mock_api.delete_resources_by_prefix.assert_called_once_with(
            "jsm-articles/raw/j1", resource_type="raw"
        )

        # Get stats
        count, mb = svc.get_stats("raw/")
        assert count == 1
        assert mb == 1.0

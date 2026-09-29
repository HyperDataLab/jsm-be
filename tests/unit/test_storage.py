from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.pipeline import storage as storage_module
from app.pipeline.local_filesystem_storage import LocalFilesystemStorage, StoragePathError
from app.pipeline.storage_interface import ObjectStorage


def test_local_filesystem_storage_round_trip_uses_artifacts_root(tmp_path: Path):
    storage = LocalFilesystemStorage(
        storage_root=tmp_path / "storage",
        staging_root=tmp_path / "staging",
        artifacts_root=tmp_path / "artifacts",
    )

    reference = storage.upload_bytes("raw/journal/article.xml", b"<article />", "application/xml")

    assert Path(reference) == tmp_path / "artifacts" / "raw" / "journal" / "article.xml"
    assert storage.get_bytes("raw/journal/article.xml") == b"<article />"
    assert storage.storage_root == (tmp_path / "storage").resolve()
    assert storage.staging_root == (tmp_path / "staging").resolve()
    assert storage.artifacts_root == (tmp_path / "artifacts").resolve()
    assert isinstance(storage, ObjectStorage)


def test_local_filesystem_storage_keeps_staging_separate_from_artifacts(tmp_path: Path):
    storage = LocalFilesystemStorage(root=tmp_path / "storage")

    reference = storage.upload_staging_bytes("staging/journal/article.pdf", b"%PDF")

    assert Path(reference) == tmp_path / "storage" / "staging" / "journal" / "article.pdf"
    assert storage.get_staging_bytes("staging/journal/article.pdf") == b"%PDF"
    with pytest.raises(FileNotFoundError):
        storage.get_bytes("staging/journal/article.pdf")

    storage.delete_staging_object("staging/journal/article.pdf")
    with pytest.raises(FileNotFoundError):
        storage.get_staging_bytes("staging/journal/article.pdf")


@pytest.mark.parametrize(
    "object_name",
    [
        "../outside.xml",
        r"..\outside.xml",
        "raw/../../outside.xml",
        "/absolute/outside.xml",
        r"\server\share\outside.xml",
        r"C:\outside.xml",
        "C:/outside.xml",
    ],
)
def test_local_filesystem_storage_rejects_traversal_and_absolute_names(
    tmp_path: Path, object_name: str
):
    storage = LocalFilesystemStorage(root=tmp_path / "storage")

    with pytest.raises(StoragePathError):
        storage.upload_bytes(object_name, b"blocked")

    assert list(tmp_path.rglob("outside.xml")) == []


def test_local_filesystem_storage_rejects_symlink_escape(tmp_path: Path):
    storage = LocalFilesystemStorage(root=tmp_path / "storage")
    outside = tmp_path / "outside"
    outside.mkdir()
    link = storage.artifacts_root / "linked"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlink creation is unavailable in this environment")

    with pytest.raises(StoragePathError):
        storage.upload_bytes("linked/escaped.xml", b"blocked")

    assert not (outside / "escaped.xml").exists()


def test_local_filesystem_storage_deletes_only_the_requested_prefix(tmp_path: Path):
    storage = LocalFilesystemStorage(root=tmp_path / "storage")
    storage.upload_bytes("raw/job/one.xml", b"one")
    storage.upload_bytes("raw/job/two.xml", b"two")
    storage.upload_bytes("raw/other/keep.xml", b"keep")

    assert storage.delete_prefix("raw/job") == 2
    assert storage.get_bytes("raw/other/keep.xml") == b"keep"
    with pytest.raises(FileNotFoundError):
        storage.get_bytes("raw/job/one.xml")


def test_desktop_factory_does_not_construct_minio(tmp_path: Path):
    with patch.object(storage_module, "Minio") as minio:
        storage = storage_module.create_storage_service(
            "desktop",
            storage_root=tmp_path / "storage",
            staging_root=tmp_path / "staging",
            artifacts_root=tmp_path / "artifacts",
        )

    assert isinstance(storage, LocalFilesystemStorage)
    minio.assert_not_called()


def test_server_minio_bucket_probe_is_deferred_until_first_upload():
    client = MagicMock()
    client.bucket_exists.return_value = True

    with patch.object(storage_module, "Minio", return_value=client):
        storage = storage_module.StorageService(profile="server")

    assert storage.use_minio is True
    assert storage.client is client
    client.bucket_exists.assert_not_called()

    storage.upload_bytes("raw/article.xml", b"xml", content_type="application/xml")

    client.bucket_exists.assert_called_once_with(storage.bucket)
    client.put_object.assert_called_once()

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.core.config import settings
from app.core.database import get_engine
from app.core.dependencies import get_token_from_header
from app.core.exceptions import UnauthorizedException
from app.core.security import decode_token
from app.pipeline.local_jobs import has_active_jobs

router = APIRouter(prefix="/local-data", tags=["Local data"])
_FORMAT = "jsm-local-data"
_VERSION = 1
_REQUIRED_TABLES = {
    "users",
    "journals",
    "journal_configurations",
    "analysis_jobs",
    "job_articles",
    "manuscript_evaluations",
}


def _require_local_mode() -> Path:
    if not settings.LOCAL_MODE:
        raise HTTPException(status_code=404, detail="Local data transfer is disabled")
    return settings.local_data_dir


def _require_local_session(token: str = Depends(get_token_from_header)) -> dict:
    payload = decode_token(token)
    if not payload or payload.get("token_use") != "local_session":
        raise UnauthorizedException(detail="A valid local session is required.")
    return payload


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sqlite_backup(source_path: Path, destination_path: Path) -> None:
    source = sqlite3.connect(source_path)
    destination = sqlite3.connect(destination_path)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()


def _add_file_to_archive(archive: zipfile.ZipFile, path: Path, name: str) -> dict[str, object]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as source, archive.open(name, "w") as destination:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            destination.write(chunk)
            digest.update(chunk)
            size += len(chunk)
    return {"sha256": digest.hexdigest(), "size": size}


@router.get("/export")
def export_local_data(_current_user=Depends(_require_local_session)):
    root = _require_local_mode()
    if has_active_jobs():
        raise HTTPException(
            status_code=409,
            detail="Wait for the current analysis job to finish before exporting a backup.",
        )
    database_url_path = get_engine().url.database
    if database_url_path is None:
        raise HTTPException(
            status_code=500,
            detail="The local database path is unavailable.",
        )
    db_path = Path(database_url_path)
    if not db_path.is_file():
        raise HTTPException(status_code=404, detail="Local database has not been created")

    fd, export_name = tempfile.mkstemp(prefix="jsm-export-", suffix=".zip", dir=root)
    os.close(fd)
    export_path = Path(export_name)
    staged_db = export_path.with_suffix(".sqlite3")
    files: dict[str, dict[str, object]] = {}
    try:
        _sqlite_backup(db_path, staged_db)
        files["database/jsm.sqlite3"] = {
            "sha256": _sha256(staged_db),
            "size": staged_db.stat().st_size,
        }

        raw_root = root / "raw"
        raw_files = []
        if raw_root.exists():
            raw_files = [
                path for path in raw_root.rglob("*") if path.is_file() and not path.is_symlink()
            ]

        with zipfile.ZipFile(
            export_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3
        ) as archive:
            archive.write(staged_db, "database/jsm.sqlite3")
            for path in raw_files:
                relative = path.relative_to(raw_root).as_posix()
                archive_name = f"raw/{relative}"
                files[archive_name] = _add_file_to_archive(archive, path, archive_name)
            manifest = {
                "format": _FORMAT,
                "version": _VERSION,
                "created_at": datetime.now(UTC).isoformat(),
                "files": files,
            }
            archive.writestr("manifest.json", json.dumps(manifest, indent=2))
    except Exception:
        export_path.unlink(missing_ok=True)
        raise
    finally:
        staged_db.unlink(missing_ok=True)

    return FileResponse(
        export_path,
        media_type="application/zip",
        filename=f"jsm-local-data-{datetime.now(UTC):%Y%m%d-%H%M%S}.zip",
        background=BackgroundTask(export_path.unlink, missing_ok=True),
    )


@router.post("/import")
def import_local_data(
    archive_file: UploadFile = File(...),
    replace_existing: bool = Form(...),
    _current_user=Depends(_require_local_session),
):
    """Restore a versioned export. Existing data is retained as a backup."""
    root = _require_local_mode()
    if not replace_existing:
        raise HTTPException(
            status_code=409,
            detail="Confirm replacing this machine's local database and documents.",
        )

    with tempfile.TemporaryDirectory(prefix="jsm-restore-", dir=root) as temp_dir:
        staging = Path(temp_dir)
        uploaded = staging / "upload.zip"
        with uploaded.open("wb") as destination:
            shutil.copyfileobj(archive_file.file, destination)

        try:
            with zipfile.ZipFile(uploaded) as package:
                members = package.infolist()
                member_names = [member.filename for member in members]
                if len(member_names) != len(set(member_names)):
                    raise HTTPException(
                        status_code=400, detail="Duplicate archive paths are not allowed."
                    )
                total_size = sum(member.file_size for member in members)
                if total_size > 5 * 1024**3:
                    raise HTTPException(status_code=413, detail="The data archive is too large.")
                for member in members:
                    path = PurePosixPath(member.filename)
                    if path.is_absolute() or ".." in path.parts or "\\" in member.filename:
                        raise HTTPException(status_code=400, detail="Unsafe archive path.")
                    if member.filename != "manifest.json" and not (
                        member.filename == "database/jsm.sqlite3"
                        or member.filename.startswith("raw/")
                    ):
                        raise HTTPException(status_code=400, detail="Unexpected archive contents.")

                manifest = json.loads(package.read("manifest.json"))
                if manifest.get("format") != _FORMAT or manifest.get("version") != _VERSION:
                    raise HTTPException(
                        status_code=400, detail="Unsupported local data archive version."
                    )
                declared_files = manifest.get("files")
                if not isinstance(declared_files, dict):
                    raise HTTPException(status_code=400, detail="Archive manifest is invalid.")
                if set(declared_files) != set(member_names) - {"manifest.json"}:
                    raise HTTPException(
                        status_code=400, detail="Archive manifest does not match its files."
                    )

                for name, metadata in declared_files.items():
                    if name not in package.namelist() or not isinstance(metadata, dict):
                        raise HTTPException(
                            status_code=400, detail="Archive manifest is incomplete."
                        )
                    digest = hashlib.sha256()
                    size = 0
                    with package.open(name) as contents:
                        for chunk in iter(lambda: contents.read(1024 * 1024), b""):
                            digest.update(chunk)
                            size += len(chunk)
                    if digest.hexdigest() != metadata.get("sha256") or size != metadata.get("size"):
                        raise HTTPException(status_code=400, detail=f"Checksum failed: {name}")

                database_member = staging / "database" / "jsm.sqlite3"
                database_member.parent.mkdir(parents=True, exist_ok=True)
                with (
                    package.open("database/jsm.sqlite3") as source,
                    database_member.open("wb") as destination,
                ):
                    shutil.copyfileobj(source, destination)
                for name in declared_files:
                    if name.startswith("raw/"):
                        target = staging.joinpath(*PurePosixPath(name).parts)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with package.open(name) as source, target.open("wb") as destination:
                            shutil.copyfileobj(source, destination)
        except zipfile.BadZipFile as exc:
            raise HTTPException(
                status_code=400, detail="The uploaded file is not a valid ZIP archive."
            ) from exc
        except (KeyError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=400, detail="Archive manifest or database is missing."
            ) from exc

        candidate = sqlite3.connect(staging / "database" / "jsm.sqlite3")
        try:
            integrity = candidate.execute("PRAGMA integrity_check").fetchone()
            tables = {
                row[0]
                for row in candidate.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
        finally:
            candidate.close()
        if not integrity or integrity[0] != "ok" or not _REQUIRED_TABLES.issubset(tables):
            raise HTTPException(
                status_code=400, detail="The archive database is incomplete or damaged."
            )

        if has_active_jobs():
            raise HTTPException(
                status_code=409,
                detail="Wait for the current analysis job to finish before restoring a backup.",
            )

        database_url_path = get_engine().url.database
        if database_url_path is None:
            raise HTTPException(
                status_code=500,
                detail="The local database path is unavailable.",
            )
        db_path = Path(database_url_path)
        timestamp = f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{os.urandom(3).hex()}"
        database_backup = root / f"jsm.sqlite3.backup-{timestamp}"
        raw_root = root / "raw"
        raw_backup = root / f"raw.backup-{timestamp}"
        engine = get_engine()
        engine.dispose()
        try:
            _sqlite_backup(db_path, database_backup)
            Path(f"{db_path}-wal").unlink(missing_ok=True)
            Path(f"{db_path}-shm").unlink(missing_ok=True)
            os.replace(staging / "database" / "jsm.sqlite3", db_path)
            if raw_root.exists():
                os.replace(raw_root, raw_backup)
            incoming_raw = staging / "raw"
            if incoming_raw.exists():
                os.replace(incoming_raw, raw_root)
            else:
                raw_root.mkdir(parents=True, exist_ok=True)
            from app.pipeline.local_jobs import start_pending_jobs

            start_pending_jobs()
        except Exception:
            if database_backup.exists():
                os.replace(database_backup, db_path)
            if raw_backup.exists() and not raw_root.exists():
                os.replace(raw_backup, raw_root)
            raise

    return {
        "data": {
            "restored": True,
            "database_backup": database_backup.name,
            "documents_backup": raw_backup.name if raw_backup.exists() else None,
        }
    }

import hashlib
import io
import json
import sqlite3
import zipfile
from contextlib import closing

from fastapi import UploadFile
from sqlalchemy import create_engine

import app.modules.local_data.router as local_data_router
from app.pipeline import local_jobs


def test_import_replaces_local_database_and_keeps_backup(tmp_path, monkeypatch):
    root = tmp_path / "local-data"
    root.mkdir()
    database_path = root / "jsm.sqlite3"

    with closing(sqlite3.connect(database_path)) as database:
        database.execute("CREATE TABLE records (value TEXT NOT NULL)")
        database.execute("INSERT INTO records VALUES ('before')")
        database.commit()

    candidate_path = tmp_path / "candidate.sqlite3"
    with closing(sqlite3.connect(candidate_path)) as database:
        database.execute("CREATE TABLE records (value TEXT NOT NULL)")
        database.execute("INSERT INTO records VALUES ('after')")
        database.commit()
    candidate_bytes = candidate_path.read_bytes()

    manifest = {
        "format": local_data_router._FORMAT,
        "version": local_data_router._VERSION,
        "files": {
            "database/jsm.sqlite3": {
                "sha256": hashlib.sha256(candidate_bytes).hexdigest(),
                "size": len(candidate_bytes),
            }
        },
    }
    archive_bytes = io.BytesIO()
    with zipfile.ZipFile(archive_bytes, "w") as archive:
        archive.writestr("database/jsm.sqlite3", candidate_bytes)
        archive.writestr("manifest.json", json.dumps(manifest))

    monkeypatch.setattr(local_data_router, "_require_local_mode", lambda: root)
    monkeypatch.setattr(local_data_router, "_REQUIRED_TABLES", {"records"})
    monkeypatch.setattr(local_data_router, "has_active_jobs", lambda: False)
    engine = create_engine(f"sqlite:///{database_path}")
    monkeypatch.setattr(local_data_router, "get_engine", lambda: engine)
    monkeypatch.setattr(local_jobs, "start_pending_jobs", lambda: None)

    result = local_data_router.import_local_data(
        archive_file=UploadFile(file=io.BytesIO(archive_bytes.getvalue()), filename="backup.zip"),
        replace_existing=True,
        _current_user={},
    )

    with closing(sqlite3.connect(database_path)) as database:
        assert database.execute("SELECT value FROM records").fetchone() == ("after",)
    backup_path = root / result["data"]["database_backup"]
    with closing(sqlite3.connect(backup_path)) as database:
        assert database.execute("SELECT value FROM records").fetchone() == ("before",)

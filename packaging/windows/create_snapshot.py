"""Validate and sanitize a local-data export for use as an installer seed."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import zipfile
from pathlib import Path, PurePosixPath

FORMAT = "jsm-local-data"
VERSION = 1
REQUIRED_TABLES = {
    "users",
    "journals",
    "journal_configurations",
    "analysis_jobs",
    "job_articles",
    "manuscript_evaluations",
}


def hash_member(archive: zipfile.ZipFile, name: str) -> str:
    digest = hashlib.sha256()
    with archive.open(name) as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_snapshot(source: Path, output: Path) -> None:
    with zipfile.ZipFile(source) as archive:
        members = archive.infolist()
        names = [member.filename for member in members]
        if len(names) != len(set(names)) or sum(m.file_size for m in members) > 5 * 1024**3:
            raise ValueError("Archive has duplicate paths or exceeds the 5 GiB limit")
        for name in names:
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or "\\" in name:
                raise ValueError(f"Unsafe archive path: {name}")
            if name != "manifest.json" and not (
                name == "database/jsm.sqlite3" or name.startswith("raw/")
            ):
                raise ValueError(f"Unexpected archive content: {name}")

        manifest = json.loads(archive.read("manifest.json"))
        files = manifest.get("files")
        if manifest.get("format") != FORMAT or manifest.get("version") != VERSION:
            raise ValueError("Unsupported local data archive version")
        if not isinstance(files, dict) or set(files) != set(names) - {"manifest.json"}:
            raise ValueError("Archive manifest does not match its files")
        for name, metadata in files.items():
            if not isinstance(metadata, dict) or hash_member(archive, name) != metadata.get("sha256"):
                raise ValueError(f"Archive checksum failed: {name}")

        if output.exists():
            raise ValueError(f"Snapshot output already exists: {output}")
        database_dir = output / "database"
        database_dir.mkdir(parents=True)
        with archive.open("database/jsm.sqlite3") as source_db:
            with (database_dir / "jsm.sqlite3").open("wb") as destination_db:
                shutil.copyfileobj(source_db, destination_db)
        for name in files:
            if name.startswith("raw/"):
                target = output.joinpath(*PurePosixPath(name).parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(name) as source_file, target.open("wb") as destination_file:
                    shutil.copyfileobj(source_file, destination_file)

    db_path = database_dir / "jsm.sqlite3"
    connection = sqlite3.connect(db_path)
    try:
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Snapshot database failed SQLite integrity check")
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if not REQUIRED_TABLES.issubset(tables):
            raise ValueError("Snapshot database is missing required JSM tables")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("DELETE FROM manuscript_evaluations")
        connection.execute("DELETE FROM users")
        connection.execute(
            "UPDATE analysis_jobs SET status='FAILED', current_step='SNAPSHOT_SEED', "
            "error_message='Imported as a read-only installer snapshot' "
            "WHERE status IN ('PENDING', 'RUNNING')"
        )
        connection.commit()
    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    create_snapshot(args.input, args.output)


if __name__ == "__main__":
    main()

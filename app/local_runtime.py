"""Loopback-only entry point for the installed Windows desktop companion API."""

from __future__ import annotations

import ctypes
import logging
import os
import shutil
import sys
import threading
from pathlib import Path

import uvicorn

from app.core.config import settings
from app.main import app

logger = logging.getLogger("jsm.local_runtime")


def _configure_standard_streams() -> None:
    """Keep Windows output from crashing on localized diagnostic messages."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="backslashreplace")
        except (OSError, ValueError):
            pass


_configure_standard_streams()


def _seed_first_run() -> None:
    data_root = settings.local_data_dir
    target_db = data_root / "db" / "jsm.sqlite3"
    if target_db.exists() and target_db.stat().st_size > 0:
        return

    if getattr(sys, "frozen", False):
        snapshot_root = Path(sys.executable).resolve().parent / "snapshot"
    else:
        snapshot_root = Path(__file__).resolve().parents[1] / "packaging" / "windows" / "snapshot"
    source_db = snapshot_root / "database" / "jsm.sqlite3"
    if not source_db.is_file():
        return

    target_db.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_db, target_db)
    source_raw = snapshot_root / "raw"
    if source_raw.is_dir():
        shutil.copytree(source_raw, data_root / "raw", dirs_exist_ok=True)


def _stop_when_parent_exits(server: uvicorn.Server, parent_pid: int) -> None:
    if os.name == "nt":
        win_dll = getattr(ctypes, "WinDLL", None)
        if win_dll is None:
            raise RuntimeError("ctypes.WinDLL is unavailable on Windows")
        kernel32 = win_dll("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
        kernel32.WaitForSingleObject.restype = ctypes.c_uint32
        kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)

        process_handle = kernel32.OpenProcess(0x00100000, False, parent_pid)
        if process_handle:
            kernel32.WaitForSingleObject(process_handle, 0xFFFFFFFF)
            kernel32.CloseHandle(process_handle)
        server.should_exit = True
        return

    while True:
        try:
            os.kill(parent_pid, 0)
        except OSError:
            server.should_exit = True
            return
        threading.Event().wait(2)


def main() -> None:
    if not settings.LOCAL_MODE:
        raise RuntimeError("The packaged local service requires LOCAL_MODE=true")

    _seed_first_run()
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=settings.API_PORT,
        log_level="warning",
        access_log=False,
        workers=1,
    )
    server = uvicorn.Server(config)
    parent_value = os.environ.get("JSM_PARENT_PID")
    if parent_value:
        threading.Thread(
            target=_stop_when_parent_exits,
            args=(server, int(parent_value)),
            name="jsm-parent-watch",
            daemon=True,
        ).start()
    logger.info("Starting local API on 127.0.0.1:%d", settings.API_PORT)
    server.run()


if __name__ == "__main__":
    main()

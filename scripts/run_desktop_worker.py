"""PyInstaller entrypoint for the desktop worker sidecar."""

import os
import threading
from pathlib import Path

os.environ.setdefault("RUNTIME_PROFILE", "desktop")

from app.core.runtime_logging import configure_runtime_logging
from app.pipeline.worker import run_local_worker

if __name__ == "__main__":
    configure_runtime_logging("worker")
    stop_event = threading.Event()
    stop_file = Path(os.environ["JSM_STOP_FILE"]) if os.environ.get("JSM_STOP_FILE") else None

    def watch_stop_file() -> None:
        while not stop_event.wait(0.1):
            if stop_file is not None and stop_file.exists():
                stop_event.set()
                return

    watcher = threading.Thread(target=watch_stop_file, daemon=True)
    watcher.start()
    run_local_worker(stop_event=stop_event)

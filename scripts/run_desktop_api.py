"""PyInstaller entrypoint for the desktop API sidecar."""

import os
import threading
import time
from pathlib import Path

os.environ.setdefault("RUNTIME_PROFILE", "desktop")
if os.environ.get("JSM_RUNTIME_TOKEN"):
    # Set this before importing app.main. The settings singleton is created
    # during that import and must see the supervisor-issued token.
    os.environ["LOCAL_RUNTIME_TOKEN"] = os.environ["JSM_RUNTIME_TOKEN"]

import uvicorn

from app.core.runtime_logging import configure_runtime_logging
from app.main import app


def main() -> None:
    configure_runtime_logging("api")
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=os.environ.get("JSM_API_HOST", "127.0.0.1"),
            port=int(os.environ.get("JSM_API_PORT", os.environ.get("API_PORT", "8000"))),
            reload=False,
            access_log=False,
        )
    )
    stop_file = Path(os.environ["JSM_STOP_FILE"]) if os.environ.get("JSM_STOP_FILE") else None

    def watch_stop_file() -> None:
        while not server.should_exit:
            if stop_file is not None and stop_file.exists():
                server.should_exit = True
                return
            time.sleep(0.1)

    watcher = threading.Thread(target=watch_stop_file, daemon=True)
    watcher.start()
    server.run()


if __name__ == "__main__":
    main()

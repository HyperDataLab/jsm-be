"""File logging setup for packaged desktop sidecars."""

from __future__ import annotations

import logging
from pathlib import Path

from app.core.config import settings


def configure_runtime_logging(component: str) -> Path:
    """Configure a component-specific log under the user data directory."""

    safe_component = "".join(char if char.isalnum() or char in "-_" else "_" for char in component)
    if not safe_component:
        raise ValueError("Log component must not be empty")
    log_directory = settings.logs_dir
    log_directory.mkdir(parents=True, exist_ok=True)
    log_path = log_directory / f"{safe_component}.log"
    handler = logging.FileHandler(log_path, encoding="utf-8")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[handler],
        force=True,
    )
    return log_path

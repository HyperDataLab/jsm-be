"""User-writable application paths used by the desktop runtime."""

import ntpath
import os
import sys
from collections.abc import Mapping
from pathlib import Path

DEFAULT_APP_NAME = "JSM"
DEFAULT_SQLITE_FILENAME = "jsm.sqlite3"


def get_local_appdata_root(
    *,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: str | Path | None = None,
) -> Path:
    """Return the platform's user data root without creating directories.

    Windows follows ``%LOCALAPPDATA%`` semantics. Other platforms use
    ``XDG_DATA_HOME`` when present and otherwise ``~/.local/share``. Inputs
    are injectable so behavior can be tested on any host.
    """
    environment = os.environ if env is None else env
    platform_name = sys.platform if platform is None else platform

    if platform_name.startswith("win"):
        local_appdata = environment.get("LOCALAPPDATA")
        if local_appdata:
            return Path(local_appdata).expanduser()

        user_profile = environment.get("USERPROFILE")
        if user_profile:
            return Path(user_profile).expanduser() / "AppData" / "Local"

        return Path(home or Path.home()).expanduser() / "AppData" / "Local"

    xdg_data_home = environment.get("XDG_DATA_HOME")
    if xdg_data_home:
        return Path(xdg_data_home).expanduser()

    return Path(home or Path.home()).expanduser() / ".local" / "share"


def get_app_data_dir(
    *,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: str | Path | None = None,
    app_name: str = DEFAULT_APP_NAME,
) -> Path:
    """Return the application directory below the user data root."""
    return get_local_appdata_root(env=env, platform=platform, home=home) / app_name


def get_data_dir(
    *,
    app_data_dir: str | Path | None = None,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: str | Path | None = None,
) -> Path:
    """Return the user-writable data directory for the application."""
    base_dir = (
        Path(app_data_dir)
        if app_data_dir is not None
        else get_app_data_dir(env=env, platform=platform, home=home)
    )
    return base_dir.expanduser() / "data"


def get_sqlite_path(
    *,
    app_data_dir: str | Path | None = None,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: str | Path | None = None,
    filename: str = DEFAULT_SQLITE_FILENAME,
) -> Path:
    """Return the SQLite database path under the application data directory."""
    return (
        get_data_dir(
            app_data_dir=app_data_dir,
            env=env,
            platform=platform,
            home=home,
        )
        / filename
    )


def get_storage_dir(*, app_data_dir: str | Path | None = None) -> Path:
    """Return the durable/staging file root for desktop processing."""
    base_dir = Path(app_data_dir) if app_data_dir is not None else get_app_data_dir()
    return base_dir.expanduser() / "storage"


def get_logs_dir(*, app_data_dir: str | Path | None = None) -> Path:
    """Return the user-writable application log directory."""
    base_dir = Path(app_data_dir) if app_data_dir is not None else get_app_data_dir()
    return base_dir.expanduser() / "logs"


def sqlite_url(path: str | Path) -> str:
    """Build a SQLAlchemy SQLite URL from an absolute filesystem path."""
    raw_path = os.fspath(path)
    filesystem_path = Path(raw_path).expanduser()

    if filesystem_path.is_absolute():
        url_path = filesystem_path.as_posix()
    elif ntpath.isabs(raw_path):
        # Keep Windows path tests portable when they run on POSIX.
        url_path = raw_path.replace("\\", "/")
    else:
        raise ValueError("SQLite database paths must be absolute")

    return f"sqlite:///{url_path}"

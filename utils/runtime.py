"""Runtime paths shared by source and packaged application modes."""

from __future__ import annotations

import os
import sys
from pathlib import Path


APP_DATA_NAME = "DataPilot Lite"


def is_packaged_app() -> bool:
    """Return whether code is running inside a PyInstaller executable."""

    return bool(getattr(sys, "frozen", False))


def get_user_data_directory() -> Path | None:
    """Return the persistent per-user directory used by the packaged app."""

    override = os.environ.get("DATAPILOT_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    if not is_packaged_app():
        return None

    local_app_data = os.environ.get("LOCALAPPDATA")
    base = (
        Path(local_app_data)
        if local_app_data
        else Path.home() / "AppData" / "Local"
    )
    return base / APP_DATA_NAME


def get_runtime_root(project_root: str | Path) -> Path:
    """Return the writable application root for the current run mode."""

    user_directory = get_user_data_directory()
    return user_directory if user_directory is not None else Path(project_root)


def get_database_path(project_root: str | Path) -> Path:
    """Return the persistent SQLite database path."""

    return get_runtime_root(project_root) / "data" / "datapilot.db"

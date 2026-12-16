"""Where the app keeps its own data, and helpers for Windows-safe file paths."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from . import APP_ID

IS_WINDOWS = sys.platform.startswith("win")


def app_data_dir() -> Path:
    """Folder for the library database, settings, logs and DJ database backups.

    Windows: %LOCALAPPDATA%\\DJMVOrganiser. Other systems (used for development
    and tests): ~/.djmvorganiser. DJMV_DATA_DIR overrides both.
    """
    override = os.environ.get("DJMV_DATA_DIR")
    if override:
        base = Path(override)
    elif IS_WINDOWS:
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / APP_ID
    else:
        base = Path.home() / f".{APP_ID.lower()}"
    base.mkdir(parents=True, exist_ok=True)
    return base


def backups_dir() -> Path:
    d = app_data_dir() / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def logs_dir() -> Path:
    d = app_data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def documents_dir() -> Path:
    """The user's Documents folder (handles OneDrive-redirected Documents on Windows)."""
    if IS_WINDOWS:
        try:
            import ctypes
            from ctypes import wintypes

            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            # CSIDL_PERSONAL = 5 (My Documents)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
                return Path(buf.value)
        except Exception:
            pass
    return Path.home() / "Documents"


def music_dir() -> Path:
    if IS_WINDOWS:
        try:
            import ctypes
            from ctypes import wintypes

            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            # CSIDL_MYMUSIC = 13
            if ctypes.windll.shell32.SHGetFolderPathW(None, 13, None, 0, buf) == 0 and buf.value:
                return Path(buf.value)
        except Exception:
            pass
    return Path.home() / "Music"


def fs(path: str | os.PathLike) -> str:
    """Return a path string safe to hand to the file system.

    On Windows, paths of 240+ characters get the extended-length prefix
    (\\\\?\\) so moves work even when long-path support is off in Windows.
    """
    p = os.fspath(path)
    if not IS_WINDOWS:
        return p
    if p.startswith("\\\\?\\"):
        return p
    p = os.path.abspath(p)
    if len(p) < 240:
        return p
    if p.startswith("\\\\"):
        return "\\\\?\\UNC\\" + p[2:]
    return "\\\\?\\" + p


def norm_key(path: str) -> str:
    """Comparison key for a path: case-insensitive, one separator style.

    Windows paths are case-insensitive, and DJ apps store them with either
    slash, so every path match in the app goes through this.
    """
    p = path.replace("/", "\\").rstrip("\\")
    if p.startswith("\\\\?\\"):
        p = p[4:]
    return p.casefold()


def drive_of(path: str) -> str:
    """Drive letter with colon ("C:") for a Windows path, or "" if none."""
    p = path.replace("/", "\\")
    if len(p) >= 2 and p[1] == ":":
        return p[:2].upper()
    return ""

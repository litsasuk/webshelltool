"""Runtime filesystem locations.

Source runs keep everything inside the project directory. Frozen builds
(PyInstaller) use the executable directory so the database, logs and payload
templates stay writable and survive restarts.
"""

from __future__ import annotations

import sys
from pathlib import Path


def app_root() -> Path:
    """Project root in source runs, executable directory when frozen."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def data_dir() -> Path:
    """Directory for the local database and logs."""
    return app_root() / "var"


def templates_dir() -> Path:
    """Directory holding the PHP/JSP payload and encryption templates."""
    return app_root() / "resources" / "templates"

"""Runtime filesystem locations.

Source runs keep everything inside the project directory. Frozen builds
(PyInstaller) use the executable directory so the database, logs and payload
templates stay writable and survive restarts.
"""

from __future__ import annotations

import shutil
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


def _bundled_templates() -> Path | None:
    """Templates packaged inside the executable, if running frozen."""
    meipass = getattr(sys, "_MEIPASS", None)
    if not meipass:
        return None
    return Path(meipass) / "resources" / "templates"


def templates_dir() -> Path:
    """Writable template directory, seeded from the bundled copy on first run.

    A folder next to the executable wins so users can edit or add templates.
    When it does not exist yet, the bundled templates are copied there; if
    that fails (read-only location), the bundled folder is used instead.
    """
    external = app_root() / "resources" / "templates"
    if not getattr(sys, "frozen", False):
        return external
    if external.is_dir():
        return external
    bundled = _bundled_templates()
    if bundled is None or not bundled.is_dir():
        return external
    try:
        external.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(bundled, external)
    except OSError:
        return bundled
    return external

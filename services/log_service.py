"""Local application logging.

The file path, level, enabled state and retention are controlled by the
settings page. Logs stay on this machine and never include connection
passwords, proxy passwords or encryption keys.
"""

from __future__ import annotations

import logging
import time
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from threading import Lock

LOGGER_NAME = "webshelltool"
_LEVELS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
}
_lock = Lock()


def get_logger(name: str = "") -> logging.Logger:
    suffix = f".{name}" if name else ""
    return logging.getLogger(f"{LOGGER_NAME}{suffix}")


def _cleanup_old(log_path: Path, retention_days: int) -> None:
    cutoff = time.time() - max(1, retention_days) * 86400
    for candidate in log_path.parent.glob(log_path.name + ".*"):
        try:
            if candidate.stat().st_mtime < cutoff:
                candidate.unlink()
        except OSError:
            continue


def configure_logging(
    *,
    enabled: bool,
    path: str,
    level: str,
    retention_days: int,
) -> str | None:
    """Apply logging settings. Returns an error message on setup failure."""
    with _lock:
        logger = logging.getLogger(LOGGER_NAME)
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            try:
                handler.close()
            except Exception:
                pass
        logger.propagate = False

        if not enabled:
            logger.addHandler(logging.NullHandler())
            logger.setLevel(logging.CRITICAL)
            return None

        try:
            log_path = Path(path).expanduser()
            log_path.parent.mkdir(parents=True, exist_ok=True)
            handler = TimedRotatingFileHandler(
                str(log_path),
                when="midnight",
                backupCount=max(1, int(retention_days)),
                encoding="utf-8",
            )
            handler.setFormatter(
                logging.Formatter(
                    "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                    datefmt="%Y-%m-%d %H:%M:%S",
                )
            )
            logger.addHandler(handler)
            logger.setLevel(_LEVELS.get(level.upper(), logging.INFO))
            _cleanup_old(log_path, retention_days)
            return None
        except OSError as exc:
            logger.addHandler(logging.NullHandler())
            logger.setLevel(logging.CRITICAL)
            return f"无法初始化日志文件：{exc}"

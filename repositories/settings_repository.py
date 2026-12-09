"""QSettings persistence for application settings."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings

from domain.configs import (
    AppSettings,
    LogSettings,
    ProxySettings,
    SETTINGS_APP,
    SETTINGS_ORG,
)

DEFAULT_LOG_PATH = str(
    Path(__file__).resolve().parents[1]
    / "var"
    / "logs"
    / "webshelltool.log"
)


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).lower() in ("1", "true", "yes", "on")


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class SettingsRepository:
    def __init__(self, org: str = SETTINGS_ORG, app: str = SETTINGS_APP) -> None:
        self._settings = QSettings(org, app)

    def load(self) -> AppSettings:
        q = self._settings
        proxy = ProxySettings(
            enabled=_as_bool(q.value("proxy/enabled", False)),
            host=str(q.value("proxy/host", "127.0.0.1")),
            port=_as_int(q.value("proxy/port", 8080), 8080),
            auth_enabled=_as_bool(q.value("proxy/auth_enabled", False)),
            username=str(q.value("proxy/username", "")),
        )
        log = LogSettings(
            enabled=_as_bool(q.value("log/enabled", True)),
            level=str(q.value("log/level", "INFO")),
            retention_days=_as_int(q.value("log/retention_days", 14), 14),
            path=str(q.value("log/path", DEFAULT_LOG_PATH)),
        )
        old_default_path = str(
            Path.home() / ".webshelltool" / "logs" / "webshelltool.log"
        )
        legacy_project_path = str(
            Path(__file__).resolve().parents[1]
            / "data"
            / "logs"
            / "webshelltool.log"
        )
        if (
            log.path in (old_default_path, legacy_project_path)
            or not log.path.strip()
        ):
            log.path = DEFAULT_LOG_PATH
        # Earlier builds only stored placeholder log settings. Enable real
        # logging once after upgrading, while still honoring later user saves.
        if not _as_bool(q.value("log/real_logging_configured", False)):
            log.enabled = True
            log.path = DEFAULT_LOG_PATH
        return AppSettings(proxy=proxy, log=log)

    def save(self, settings: AppSettings) -> None:
        proxy = settings.proxy
        log = settings.log
        q = self._settings
        q.setValue("proxy/enabled", proxy.enabled)
        q.setValue("proxy/host", proxy.host)
        q.setValue("proxy/port", proxy.port)
        q.setValue("proxy/auth_enabled", proxy.auth_enabled)
        q.setValue("proxy/username", proxy.username)
        q.setValue("log/enabled", log.enabled)
        q.setValue("log/level", log.level)
        q.setValue("log/retention_days", log.retention_days)
        q.setValue("log/path", log.path)
        q.setValue("log/real_logging_configured", True)
        q.sync()

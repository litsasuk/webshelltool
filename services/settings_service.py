"""Application settings use case: validation, persistence and application."""

from __future__ import annotations

import time
from pathlib import Path

from domain.configs import (
    AppSettings,
    LogSettings,
    ProxySettings,
    SettingsValidationError,
)
from domain.formatting import format_size
from repositories.settings_repository import (
    DEFAULT_LOG_PATH,
    SettingsRepository,
)
from runtime.proxy_runtime import build_proxy_url, set_proxy_url
from services.log_service import configure_logging

__all__ = [
    "AppSettings",
    "DEFAULT_LOG_PATH",
    "LogSettings",
    "ProxySettings",
    "SettingsService",
    "SettingsValidationError",
    "clear_log_file",
    "default_settings",
    "ensure_log_directory",
    "format_log_status",
    "parse_log_settings",
    "parse_proxy_settings",
]


def default_settings() -> AppSettings:
    return AppSettings(log=LogSettings(path=DEFAULT_LOG_PATH))


def parse_proxy_settings(
    *,
    host: str,
    port_text: str,
    enabled: bool,
    auth_enabled: bool,
    username: str,
    password: str = "",
) -> ProxySettings:
    host = host.strip()
    if not host:
        raise SettingsValidationError("proxy_host", "请填写代理地址")
    port_text = port_text.strip()
    if not port_text.isdigit() or not 1 <= int(port_text) <= 65535:
        raise SettingsValidationError("proxy_port", "请输入有效端口（1-65535）")
    username = username.strip()
    if auth_enabled and not username:
        raise SettingsValidationError(
            "proxy_username", "启用认证时请填写代理用户名"
        )
    return ProxySettings(
        enabled=enabled,
        host=host,
        port=int(port_text),
        auth_enabled=auth_enabled,
        username=username,
        password=password if auth_enabled else "",
    )


def parse_log_settings(
    *, enabled: bool, level: str, retention_text: str, path: str
) -> LogSettings:
    retention_text = retention_text.strip()
    if not retention_text.isdigit() or not 1 <= int(retention_text) <= 3650:
        raise SettingsValidationError(
            "log_retention", "请输入有效日志保留天数（1-3650）"
        )
    path = path.strip()
    if not path:
        raise SettingsValidationError("log_path", "请填写日志文件路径")
    return LogSettings(
        enabled=enabled,
        level=level,
        retention_days=int(retention_text),
        path=path,
    )


def configure_proxy(proxy: ProxySettings) -> None:
    """Apply the upstream HTTP proxy to all subsequent WebShell requests."""
    if not proxy.enabled:
        set_proxy_url(None)
        return
    username = proxy.username if proxy.auth_enabled else ""
    password = proxy.password if proxy.auth_enabled else ""
    set_proxy_url(
        build_proxy_url(proxy.host, proxy.port, username, password)
    )


class SettingsService:
    def __init__(self, repository: SettingsRepository | None = None) -> None:
        self._repository = repository or SettingsRepository()
        self.last_log_error: str | None = None

    def load(self) -> AppSettings:
        settings = self._repository.load()
        configure_proxy(settings.proxy)
        self.last_log_error = configure_logging(
            enabled=settings.log.enabled,
            path=settings.log.path,
            level=settings.log.level,
            retention_days=settings.log.retention_days,
        )
        return settings

    def save(self, settings: AppSettings) -> None:
        self._repository.save(settings)
        configure_proxy(settings.proxy)
        self.last_log_error = configure_logging(
            enabled=settings.log.enabled,
            path=settings.log.path,
            level=settings.log.level,
            retention_days=settings.log.retention_days,
        )


def format_log_status(path_text: str) -> str:
    path_text = path_text.strip()
    if not path_text:
        return "未设置路径"
    path = Path(path_text)
    try:
        stat = path.stat()
    except OSError:
        return "文件尚未生成"
    modified = time.strftime(
        "%Y-%m-%d %H:%M", time.localtime(stat.st_mtime)
    )
    return f"{format_size(stat.st_size)} · {modified}"


def ensure_log_directory(path_text: str) -> Path:
    path_text = path_text.strip()
    if not path_text:
        raise SettingsValidationError("log_path", "请先设置日志文件路径")
    directory = Path(path_text).parent
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def clear_log_file(path_text: str) -> None:
    path_text = path_text.strip()
    if not path_text:
        raise SettingsValidationError("log_path", "请先设置日志文件路径")
    path = Path(path_text)
    if not path.exists():
        raise FileNotFoundError(str(path))
    path.write_text("", encoding="utf-8")

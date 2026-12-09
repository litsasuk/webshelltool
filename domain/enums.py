"""Enumerations shared by domain models, services and UI."""

from __future__ import annotations

from enum import Enum


class ShellType(str, Enum):
    PHP = "PHP"
    JSP = "JSP"


class AssetStatus(str, Enum):
    UNKNOWN = "unknown"
    CHECKING = "checking"
    ONLINE = "online"
    OFFLINE = "offline"


STATUS_TEXT = {
    AssetStatus.UNKNOWN: "未检测",
    AssetStatus.CHECKING: "检测中",
    AssetStatus.ONLINE: "在线",
    AssetStatus.OFFLINE: "离线",
}

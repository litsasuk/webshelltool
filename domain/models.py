"""Core data models shared by services, clients and UI."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field

from .enums import AssetStatus, ShellType, STATUS_TEXT

__all__ = [
    "Asset",
    "AssetStatus",
    "ShellResult",
    "ShellType",
    "STATUS_TEXT",
]


@dataclass(slots=True)
class Asset:
    """One WebShell asset record."""

    name: str
    url: str
    shell_type: ShellType = ShellType.PHP
    method: str = "POST"
    secret: str = ""
    cipher: str = "默认"
    crypto_chain: str = "[]"
    remark: str = ""
    os_info: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    status: AssetStatus = AssetStatus.UNKNOWN
    latency_ms: int | None = None
    last_checked: float | None = None
    created_at: float = field(default_factory=time.time)


@dataclass(slots=True)
class ShellResult:
    """Result of a single WebShell request."""

    ok: bool
    output: str = ""
    status_code: int | None = None
    elapsed_ms: int = 0
    error: str = ""

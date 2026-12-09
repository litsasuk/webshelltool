"""Asset connectivity checks and form normalization.

All target requests go through :mod:`clients`; this module only decides whether a
check can use the real WebShell client and normalizes asset form values for the
GUI.
"""

from __future__ import annotations

import json
import random
import re
import secrets
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from urllib.parse import urlparse

from PySide6.QtCore import QObject, QTimer, Signal

from clients import client_for_asset
from domain.models import Asset, AssetStatus, ShellType, STATUS_TEXT
from repositories.asset_repository import AssetStore
from services.log_service import get_logger
from services.os_probe import probe_os

_log = get_logger("assets")

_URL_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
_CHALLENGE_PREFIX = "__W"


def normalize_url(raw: str) -> str | None:
    url = raw.strip()
    if not url or any(char.isspace() for char in url):
        return None
    if not _URL_SCHEME.match(url):
        url = "http://" + url
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    return url


def suggest_name(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or parsed.netloc
    filename = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    return f"{host}/{filename}" if filename and filename != host else host


@dataclass(slots=True)
class AssetCheckResult:
    ok: bool
    latency_ms: int = 0
    error: str = ""
    os_info: str = ""


def supports_remote_check(asset: Asset) -> bool:
    """Whether an asset has enough configuration for a remote check."""
    return bool(asset.secret) and asset.shell_type in (
        ShellType.PHP,
        ShellType.JSP,
    )


def _probe_target(client) -> tuple[int, int | None, bool, str]:
    """Run a random output command and check the response marker."""
    challenge = f"{_CHALLENGE_PREFIX}{secrets.token_hex(4)}__"
    echoed = client.run_command(f"echo {challenge}")
    if echoed.status_code is None:
        return echoed.elapsed_ms, None, False, echoed.error
    if challenge not in echoed.output:
        return (
            echoed.elapsed_ms,
            echoed.status_code,
            False,
            "响应中未包含随机校验字符串",
        )
    return echoed.elapsed_ms, echoed.status_code, True, ""


def check_asset_target(asset: Asset, timeout: float = 8.0) -> AssetCheckResult:
    """Check PHP and JSP assets with the same marker/command flow.

    Command payload mode is tried first (generated shells and direct-command
    one-liners); eval mode is a fallback for legacy PHP eval one-liners. The
    generated client ignores the mode and uses the configured communication
    and encryption chain for both PHP and JSP.
    """
    elapsed_ms = 0
    error = ""
    for payload_mode in ("command", "eval"):
        try:
            client = client_for_asset(
                asset, timeout=timeout, payload_mode=payload_mode
            )
            elapsed_ms, status, ok, error = _probe_target(client)
        except Exception as exc:
            return AssetCheckResult(False, error=str(exc))

        if ok:
            _log.info(
                "资产在线 [%s]：%d ms", asset.name, elapsed_ms
            )
            return AssetCheckResult(
                True,
                elapsed_ms,
                "",
                probe_os(client),
            )
        if status is None:
            _log.warning(
                "资产离线 [%s]：%s", asset.name, error or "请求失败"
            )
            return AssetCheckResult(False, elapsed_ms, error)

    suffix = f"（{error}）" if error else ""
    _log.warning("资产离线 [%s]：命令检测未通过%s", asset.name, suffix)
    return AssetCheckResult(
        False,
        elapsed_ms,
        "WebShell 可访问，但命令执行检测未通过；"
        "请检查连接密码、通信方式、加密链、响应码，"
        "以及目标是否允许执行命令" + suffix,
    )


# ---------- search / filtering ----------
def normalize_query(raw: str) -> tuple[str, ...]:
    """Split a query into case-insensitive tokens (all tokens must match)."""
    return tuple(token.casefold() for token in raw.split() if token)


def _chain_algorithms(raw: str) -> str:
    try:
        chain = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return ""
    if not isinstance(chain, list):
        return ""
    return " ".join(
        str(step.get("algorithm", ""))
        for step in chain
        if isinstance(step, dict)
    )


def searchable_text(asset: Asset) -> str:
    """Fields included in search; secrets and key parameters stay excluded."""
    parts = (
        asset.name,
        asset.url,
        asset.remark,
        asset.os_info,
        asset.shell_type.value,
        asset.method,
        asset.cipher,
        _chain_algorithms(asset.crypto_chain),
        asset.status.value,
        STATUS_TEXT.get(asset.status, ""),
    )
    return "\n".join(parts).casefold()


def asset_matches(asset: Asset, tokens: Sequence[str]) -> bool:
    if not tokens:
        return True
    haystack = searchable_text(asset)
    return all(token in haystack for token in tokens)


def filter_assets(assets: Iterable[Asset], raw_query: str) -> list[Asset]:
    tokens = normalize_query(raw_query)
    items = list(assets)
    if not tokens:
        return items
    return [asset for asset in items if asset_matches(asset, tokens)]


# ---------- simulated status monitor ----------
class SimulatedStatusMonitor(QObject):
    """Placeholder monitor for assets without a configured secret."""

    check_finished = Signal(str, bool)  # asset_id, online

    def __init__(
        self,
        store: AssetStore,
        interval_ms: int = 30_000,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._store = store
        self._rng = random.Random()
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.refresh_all)
        self._timer.start()

    def ping(self, asset_id: str) -> None:
        if self._store.get(asset_id) is None:
            return
        self._store.set_status(asset_id, AssetStatus.CHECKING)
        QTimer.singleShot(
            self._rng.randint(350, 900),
            lambda aid=asset_id: self._finish(aid),
        )

    def refresh_all(self) -> None:
        for asset in self._store.all():
            if asset.secret and asset.shell_type in (
                ShellType.PHP,
                ShellType.JSP,
            ):
                continue
            self.ping(asset.id)

    def _finish(self, asset_id: str) -> None:
        if self._store.get(asset_id) is None:
            return
        online = self._rng.random() < 0.88
        latency = self._rng.randint(18, 160) if online else None
        self._store.set_status(
            asset_id,
            AssetStatus.ONLINE if online else AssetStatus.OFFLINE,
            latency,
        )
        self.check_finished.emit(asset_id, online)

"""SQLite persistence for WebShell assets."""

from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from domain.models import Asset, AssetStatus, ShellType
from domain.paths import data_dir

_DEFAULT_DB_PATH = data_dir() / "webshelltool.db"


def default_db_path() -> Path:
    override = os.environ.get("WEBSHELLTOOL_DB")
    if override:
        return Path(override)
    return _DEFAULT_DB_PATH


class AssetStore(QObject):
    """SQLite asset repository.

    WebShell secrets are stored in plain text locally; this is intended for
    local authorized testing environments only.
    """

    changed = Signal()

    def __init__(
        self,
        parent: QObject | None = None,
        db_path: str | Path | None = None,
    ) -> None:
        super().__init__(parent)
        self._assets: dict[str, Asset] = {}
        self._db_path = (
            Path(db_path) if db_path is not None else default_db_path()
        )
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self._db_path))
        self._conn.row_factory = sqlite3.Row
        self._init_db()
        self._reload()

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass

    def __del__(self) -> None:
        self.close()

    def all(self) -> list[Asset]:
        return list(self._assets.values())

    def get(self, asset_id: str) -> Asset | None:
        return self._assets.get(asset_id)

    def count_by_status(self) -> dict[AssetStatus, int]:
        counts = {status: 0 for status in AssetStatus}
        for asset in self._assets.values():
            counts[asset.status] += 1
        return counts

    def add(self, asset: Asset) -> None:
        with self._conn:
            self._insert_asset(asset)
        self._assets[asset.id] = asset
        self.changed.emit()

    def update(self, asset: Asset) -> None:
        if asset.id not in self._assets:
            return
        with self._conn:
            self._conn.execute(
                """
                UPDATE assets
                SET name = ?, url = ?, shell_type = ?, method = ?, secret = ?,
                    cipher = ?, crypto_chain = ?, remark = ?, os_info = ?
                WHERE id = ?
                """,
                (
                    asset.name,
                    asset.url,
                    asset.shell_type.value,
                    asset.method,
                    asset.secret,
                    asset.cipher,
                    asset.crypto_chain,
                    asset.remark,
                    asset.os_info,
                    asset.id,
                ),
            )
        self._assets[asset.id] = asset
        self.changed.emit()

    def remove(self, asset_id: str) -> None:
        if self._assets.pop(asset_id, None) is None:
            return
        with self._conn:
            self._conn.execute(
                "DELETE FROM assets WHERE id = ?", (asset_id,)
            )
        self.changed.emit()

    def set_status(
        self, asset_id: str, status: AssetStatus, latency_ms: int | None = None
    ) -> None:
        asset = self._assets.get(asset_id)
        if asset is None:
            return
        asset.status = status
        if status in (AssetStatus.ONLINE, AssetStatus.OFFLINE):
            asset.last_checked = time.time()
            asset.latency_ms = latency_ms
        with self._conn:
            self._conn.execute(
                """
                UPDATE assets
                SET status = ?, latency_ms = ?, last_checked = ?
                WHERE id = ?
                """,
                (
                    asset.status.value,
                    asset.latency_ms,
                    asset.last_checked,
                    asset.id,
                ),
            )
        self.changed.emit()

    def set_os_info(self, asset_id: str, os_info: str) -> None:
        asset = self._assets.get(asset_id)
        if asset is None:
            return
        os_info = (os_info or "").strip()
        if not os_info or asset.os_info == os_info:
            return
        asset.os_info = os_info
        with self._conn:
            self._conn.execute(
                "UPDATE assets SET os_info = ? WHERE id = ?",
                (asset.os_info, asset.id),
            )
        self.changed.emit()

    # ---------- SQLite ----------
    def _init_db(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS assets (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    shell_type TEXT NOT NULL,
                    method TEXT NOT NULL,
                    secret TEXT NOT NULL DEFAULT '',
                    cipher TEXT NOT NULL DEFAULT '默认',
                    crypto_chain TEXT NOT NULL DEFAULT '[]',
                    remark TEXT NOT NULL DEFAULT '',
                    os_info TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'unknown',
                    latency_ms INTEGER,
                    last_checked REAL,
                    created_at REAL NOT NULL
                )
                """
            )
            columns = {
                row[1]
                for row in self._conn.execute(
                    "PRAGMA table_info(assets)"
                ).fetchall()
            }
            if "os_info" not in columns:
                self._conn.execute(
                    "ALTER TABLE assets ADD COLUMN os_info "
                    "TEXT NOT NULL DEFAULT ''"
                )
            if "crypto_chain" not in columns:
                self._conn.execute(
                    "ALTER TABLE assets ADD COLUMN crypto_chain "
                    "TEXT NOT NULL DEFAULT '[]'"
                )

    def _reload(self) -> None:
        self._assets.clear()
        rows = self._conn.execute(
            "SELECT * FROM assets ORDER BY created_at ASC"
        ).fetchall()
        for row in rows:
            self._assets[row["id"]] = self._row_to_asset(row)

    @staticmethod
    def _row_to_asset(row: sqlite3.Row) -> Asset:
        try:
            status = AssetStatus(row["status"])
        except ValueError:
            status = AssetStatus.UNKNOWN
        if status is AssetStatus.CHECKING:
            status = AssetStatus.UNKNOWN
        try:
            shell_type = ShellType(row["shell_type"])
        except ValueError:
            shell_type = ShellType.PHP
        return Asset(
            id=row["id"],
            name=row["name"],
            url=row["url"],
            shell_type=shell_type,
            method=row["method"],
            secret=row["secret"],
            cipher=row["cipher"],
            crypto_chain=row["crypto_chain"],
            remark=row["remark"],
            os_info=row["os_info"],
            status=status,
            latency_ms=row["latency_ms"],
            last_checked=row["last_checked"],
            created_at=row["created_at"],
        )

    def _insert_asset(self, asset: Asset) -> None:
        self._conn.execute(
            """
            INSERT OR REPLACE INTO assets (
                id, name, url, shell_type, method, secret, cipher,
                crypto_chain, remark, os_info, status, latency_ms,
                last_checked, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                asset.id,
                asset.name,
                asset.url,
                asset.shell_type.value,
                asset.method,
                asset.secret,
                asset.cipher,
                asset.crypto_chain,
                asset.remark,
                asset.os_info,
                asset.status.value,
                asset.latency_ms,
                asset.last_checked,
                asset.created_at,
            ),
        )

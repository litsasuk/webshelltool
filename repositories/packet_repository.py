"""QSettings persistence for packet customization."""

from __future__ import annotations

import json

from PySide6.QtCore import QSettings

from domain.configs import PacketSettings, SETTINGS_APP, SETTINGS_ORG


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _load_pairs(value) -> list[tuple[str, str]]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return []
    if not isinstance(value, list):
        return []
    pairs: list[tuple[str, str]] = []
    for item in value:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        name = str(item[0]).strip()
        if name:
            pairs.append((name, str(item[1])))
    return pairs


class PacketRepository:
    def __init__(
        self, org: str = SETTINGS_ORG, app: str = SETTINGS_APP
    ) -> None:
        self._settings = QSettings(org, app)

    def load(self) -> PacketSettings | None:
        q = self._settings
        if not q.contains("packet/configured"):
            return None
        return PacketSettings(
            preset=str(q.value("packet/preset", "自定义")),
            accept=str(q.value("packet/accept", "")),
            user_agent=str(q.value("packet/user_agent", "")),
            content_type=str(q.value("packet/content_type", "")),
            custom_headers=_load_pairs(
                q.value("packet/custom_headers", "[]")
            ),
            query_params=_load_pairs(
                q.value("packet/query_params", "[]")
            ),
            body_params=_load_pairs(q.value("packet/body_params", "[]")),
            delay_min_ms=str(q.value("packet/delay_min_ms", "0")),
            delay_max_ms=str(q.value("packet/delay_max_ms", "0")),
            heartbeat_enabled=_as_bool(
                q.value("packet/heartbeat_enabled", False)
            ),
            heartbeat_min_seconds=str(
                q.value("packet/heartbeat_min_seconds", "60")
            ),
            heartbeat_max_seconds=str(
                q.value("packet/heartbeat_max_seconds", "120")
            ),
        )

    def save(self, settings: PacketSettings) -> None:
        q = self._settings
        q.setValue("packet/configured", True)
        q.setValue("packet/preset", settings.preset)
        q.setValue("packet/accept", settings.accept)
        q.setValue("packet/user_agent", settings.user_agent)
        q.setValue("packet/content_type", settings.content_type)
        q.setValue(
            "packet/custom_headers",
            json.dumps(settings.custom_headers, ensure_ascii=False),
        )
        q.setValue(
            "packet/query_params",
            json.dumps(settings.query_params, ensure_ascii=False),
        )
        q.setValue(
            "packet/body_params",
            json.dumps(settings.body_params, ensure_ascii=False),
        )
        q.setValue("packet/delay_min_ms", settings.delay_min_ms)
        q.setValue("packet/delay_max_ms", settings.delay_max_ms)
        q.setValue(
            "packet/heartbeat_enabled", settings.heartbeat_enabled
        )
        q.setValue(
            "packet/heartbeat_min_seconds",
            settings.heartbeat_min_seconds,
        )
        q.setValue(
            "packet/heartbeat_max_seconds",
            settings.heartbeat_max_seconds,
        )
        q.sync()

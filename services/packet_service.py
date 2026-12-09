"""Packet customization use case: persistence and runtime publication."""

from __future__ import annotations

from domain.configs import PacketSettings
from repositories.packet_repository import PacketRepository
from runtime.packet_runtime import PacketProfile, set_packet_profile
from runtime.traffic_runtime import TrafficProfile, set_traffic_profile

__all__ = ["PacketSettings", "PacketSettingsService"]


def _to_int(value, default: int) -> int:
    try:
        return max(0, int(str(value).strip()))
    except (TypeError, ValueError):
        return default


def _packet_profile(settings: PacketSettings) -> PacketProfile:
    return PacketProfile(
        accept=settings.accept,
        user_agent=settings.user_agent,
        content_type=settings.content_type,
        custom_headers=tuple(settings.custom_headers),
        body_params=tuple(settings.body_params),
        query_params=tuple(settings.query_params),
    )


def _traffic_profile(settings: PacketSettings) -> TrafficProfile:
    return TrafficProfile(
        delay_min_ms=_to_int(settings.delay_min_ms, 0),
        delay_max_ms=_to_int(settings.delay_max_ms, 0),
        heartbeat_enabled=settings.heartbeat_enabled,
        heartbeat_min_seconds=_to_int(settings.heartbeat_min_seconds, 60),
        heartbeat_max_seconds=_to_int(settings.heartbeat_max_seconds, 120),
    )


class PacketSettingsService:
    def __init__(self, repository: PacketRepository | None = None) -> None:
        self._repository = repository or PacketRepository()

    def load(self) -> PacketSettings | None:
        settings = self._repository.load()
        if settings is None:
            return None
        set_packet_profile(_packet_profile(settings))
        set_traffic_profile(_traffic_profile(settings))
        return settings

    def save(self, settings: PacketSettings) -> None:
        self._repository.save(settings)
        set_packet_profile(_packet_profile(settings))
        set_traffic_profile(_traffic_profile(settings))

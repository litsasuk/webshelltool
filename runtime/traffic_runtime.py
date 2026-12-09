"""Process-wide request pacing and heartbeat runtime.

The packet customization page publishes its frequency profile here so
WebShell clients can shape request intervals and send periodic heartbeats
while a session is active. Settings are read under a lock because heartbeats
run in background threads.
"""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TrafficProfile:
    delay_min_ms: int = 0
    delay_max_ms: int = 0
    heartbeat_enabled: bool = False
    heartbeat_min_seconds: int = 60
    heartbeat_max_seconds: int = 120


_PROFILE = TrafficProfile()
_PROFILE_LOCK = threading.Lock()


def set_traffic_profile(profile: TrafficProfile) -> None:
    global _PROFILE
    with _PROFILE_LOCK:
        _PROFILE = profile


def get_traffic_profile() -> TrafficProfile:
    with _PROFILE_LOCK:
        return _PROFILE


class TrafficPacer:
    """Keep a random delay between requests made by one client session."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last = None

    def wait(self) -> None:
        profile = get_traffic_profile()
        low = max(0, profile.delay_min_ms)
        high = max(low, profile.delay_max_ms)
        if high <= 0:
            return
        delay = random.uniform(low, high) / 1000.0
        with self._lock:
            now = time.monotonic()
            if self._last is not None:
                remaining = delay - (now - self._last)
                if remaining > 0:
                    time.sleep(remaining)
            self._last = time.monotonic()


class HeartbeatMonitor:
    """Send lightweight requests at a random interval while enabled."""

    def __init__(self, send: Callable[[], None]) -> None:
        self._send = send
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        if self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=timeout)

    def _run(self) -> None:
        while not self._stop.is_set():
            profile = get_traffic_profile()
            if not profile.heartbeat_enabled:
                self._stop.wait(1.0)
                continue
            low = max(1, profile.heartbeat_min_seconds)
            high = max(low, profile.heartbeat_max_seconds)
            interval = random.uniform(low, high)
            if self._stop.wait(interval):
                return
            if not get_traffic_profile().heartbeat_enabled:
                continue
            try:
                self._send()
            except Exception:
                continue

"""Process-wide request header and body parameter profile.

The packet customization page publishes its current configuration here so
WebShell clients can apply it to every request. The profile is immutable and
read under a lock because requests run in worker threads.
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Iterable
from dataclasses import dataclass
from threading import Lock

RANDOM_VALUE_LENGTH = 32
RANDOM_HEX_CHARS = "0123456789abcdef"
ATTACHMENT_ID_PARAMETER = "attachmentid"

SNOWFLAKE_EPOCH_MS = 1288834974657
SNOWFLAKE_WORKER_ID = 1
SNOWFLAKE_SEQUENCE_BITS = 12
SNOWFLAKE_MAX_SEQUENCE = (1 << SNOWFLAKE_SEQUENCE_BITS) - 1
SNOWFLAKE_WORKER_SHIFT = SNOWFLAKE_SEQUENCE_BITS
SNOWFLAKE_TIMESTAMP_SHIFT = SNOWFLAKE_SEQUENCE_BITS + 10

_SNOWFLAKE_LOCK = Lock()
_snowflake_last_ms = -1
_snowflake_sequence = 0

MANAGED_HEADER_NAMES = frozenset(
    {
        "host",
        "accept",
        "user-agent",
        "content-type",
        "content-length",
        "connection",
    }
)


def random_value(length: int = RANDOM_VALUE_LENGTH) -> str:
    """Return a lowercase hexadecimal value for blank body parameters."""
    length = max(1, int(length))
    return "".join(secrets.choice(RANDOM_HEX_CHARS) for _ in range(length))


def _snowflake_id() -> int:
    """Generate a monotonic 64-bit Snowflake id."""
    global _snowflake_last_ms, _snowflake_sequence
    with _SNOWFLAKE_LOCK:
        now = time.time_ns() // 1_000_000
        if now < _snowflake_last_ms:
            now = _snowflake_last_ms
        if now == _snowflake_last_ms:
            _snowflake_sequence = (
                _snowflake_sequence + 1
            ) & SNOWFLAKE_MAX_SEQUENCE
            if _snowflake_sequence == 0:
                while now <= _snowflake_last_ms:
                    time.sleep(0.001)
                    now = time.time_ns() // 1_000_000
        else:
            _snowflake_sequence = 0
        _snowflake_last_ms = now
        return (
            ((now - SNOWFLAKE_EPOCH_MS) << SNOWFLAKE_TIMESTAMP_SHIFT)
            | (SNOWFLAKE_WORKER_ID << SNOWFLAKE_WORKER_SHIFT)
            | _snowflake_sequence
        )


def _attachment_id_value() -> str:
    """Return a full Snowflake id for attachmentId."""
    return str(_snowflake_id())


@dataclass(frozen=True, slots=True)
class PacketProfile:
    accept: str = ""
    user_agent: str = ""
    content_type: str = ""
    custom_headers: tuple[tuple[str, str], ...] = ()
    body_params: tuple[tuple[str, str], ...] = ()
    query_params: tuple[tuple[str, str], ...] = ()

    def header_items(self) -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = []
        for name, value in (
            ("Accept", self.accept),
            ("User-Agent", self.user_agent),
            ("Content-Type", self.content_type),
        ):
            value = value.strip()
            if value:
                items.append((name, value))
        for name, value in self.custom_headers:
            name = name.strip()
            value = value.strip()
            if name and name.casefold() not in MANAGED_HEADER_NAMES:
                items.append((name, value))
        return items

    def headers(self) -> dict[str, str]:
        return dict(self.header_items())

    def _items(
        self,
        params: tuple[tuple[str, str], ...],
        exclude: Iterable[str] = (),
    ) -> list[tuple[str, str]]:
        """Resolve configured parameters with per-request filler values.

        Parameters left blank are filled with a fresh random value; the
        attachmentId parameter always gets a full Snowflake id. Call once
        per request.
        """
        excluded = {
            str(item).strip().casefold()
            for item in exclude
            if str(item).strip()
        }
        items: list[tuple[str, str]] = []
        for name, value in params:
            name = name.strip()
            if not name or name.casefold() in excluded:
                continue
            if name.casefold() == ATTACHMENT_ID_PARAMETER:
                value = _attachment_id_value()
            elif not value.strip():
                value = random_value()
            items.append((name, value))
        return items

    def body_items(
        self, exclude: Iterable[str] = ()
    ) -> list[tuple[str, str]]:
        """Return request-ready body parameters."""
        return self._items(self.body_params, exclude)

    def query_items(
        self, exclude: Iterable[str] = ()
    ) -> list[tuple[str, str]]:
        """Return request-ready URL query parameters."""
        return self._items(self.query_params, exclude)

    def request_items(
        self,
        password: str,
        payload: str,
        exclude: Iterable[str] = (),
    ) -> list[tuple[str, str]]:
        """Body parameters with the payload placed second to last.

        When decoy parameters are configured, the last one follows the
        payload so it is neither the first nor the final field on the wire.
        """
        items = self.body_items(exclude=(*exclude, password))
        if not items:
            return [(password, payload)]
        return [*items[:-1], (password, payload), items[-1]]


_PROFILE = PacketProfile()
_PROFILE_LOCK = Lock()


def set_packet_profile(profile: PacketProfile) -> None:
    global _PROFILE
    with _PROFILE_LOCK:
        _PROFILE = profile


def get_packet_profile() -> PacketProfile:
    with _PROFILE_LOCK:
        return _PROFILE

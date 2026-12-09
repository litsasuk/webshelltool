"""Process-wide upstream HTTP proxy configuration for WebShell clients."""

from __future__ import annotations

from urllib.parse import quote

_proxy_url: str | None = None


def set_proxy_url(url: str | None) -> None:
    global _proxy_url
    _proxy_url = url or None


def get_proxy_url() -> str | None:
    return _proxy_url


def build_proxy_url(
    host: str,
    port: int,
    username: str = "",
    password: str = "",
) -> str:
    host = host.strip()
    for prefix in ("http://", "https://"):
        if host.lower().startswith(prefix):
            host = host[len(prefix):]
            break
    host = host.rstrip("/")
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    credentials = ""
    if username:
        credentials = quote(username, safe="")
        if password:
            credentials += ":" + quote(password, safe="")
        credentials += "@"
    return f"http://{credentials}{host}:{port}"

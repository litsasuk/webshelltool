"""WebShell communication layer for authorized testing only."""

from __future__ import annotations

import httpx

from domain.models import Asset, ShellResult, ShellType

from .crypto import (
    CHAIN_ALGORITHMS,
    CryptoStep,
    encrypt_chain,
    parse_crypto_chain,
    validate_chain,
)
from .http_client import WebShellClient

__all__ = [
    "CHAIN_ALGORITHMS",
    "CryptoStep",
    "ShellResult",
    "WebShellClient",
    "check_asset",
    "client_for_asset",
    "encrypt_chain",
    "parse_crypto_chain",
    "validate_chain",
]


def client_for_asset(
    asset: Asset,
    timeout: float = 10.0,
    verify_tls: bool = True,
    transport: httpx.BaseTransport | None = None,
    payload_mode: str = "eval",
) -> WebShellClient:
    """Build a client for the asset's shell type, mode and encryption chain."""
    chain = parse_crypto_chain(getattr(asset, "crypto_chain", "[]"))

    communication = (asset.method or "POST").strip().upper()
    encrypted = (
        bool(chain)
        or asset.shell_type is ShellType.JSP
        or communication not in ("GET", "POST")
    )
    if encrypted:
        return WebShellClient(
            asset.url,
            asset.secret,
            communication,
            timeout=timeout,
            verify_tls=verify_tls,
            transport=transport,
            chain=chain,
            encrypted=True,
        )

    if asset.shell_type is not ShellType.PHP:
        raise ValueError("当前客户端仅支持 PHP 或 JSP 资产")
    if not asset.secret:
        raise ValueError("该资产未配置 WebShell 连接密码")
    if asset.cipher not in ("默认", ""):
        raise ValueError(
            "该资产使用的是旧加密配置，请重新配置加密链后再连接"
        )
    return WebShellClient(
        asset.url,
        asset.secret,
        asset.method,
        timeout=timeout,
        verify_tls=verify_tls,
        transport=transport,
        payload_mode=payload_mode,
        encrypted=False,
    )


def check_asset(
    asset: Asset,
    timeout: float = 10.0,
    verify_tls: bool = True,
    transport: httpx.BaseTransport | None = None,
    payload_mode: str = "eval",
) -> ShellResult:
    try:
        client = client_for_asset(
            asset,
            timeout=timeout,
            verify_tls=verify_tls,
            transport=transport,
            payload_mode=payload_mode,
        )
    except ValueError as exc:
        return ShellResult(False, error=str(exc))
    return client.test_connection()

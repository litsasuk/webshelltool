"""Response decoding helpers shared by all WebShell clients."""

from __future__ import annotations

import gzip
import re
import zlib

_RESPONSE_HEADER = bytes((80, 75, 3, 4, 20, 0, 6))
_RESPONSE_TAIL = b"PK\x05\x06" + b"\x00" * 18
_RESPONSE_OFFSET = 137

_EVAL_ERROR_SUFFIX = re.compile(
    r"(?:<br\s*/?>\s*)?<b>"
    r"(?:Parse|Fatal|Warning|Notice|Deprecated|Uncaught)[^<]*</b>.*\Z",
    re.IGNORECASE | re.DOTALL,
)
_PLAIN_EVAL_ERROR_SUFFIX = re.compile(
    r"(?m)^(?:Parse|Fatal|Warning|Notice|Deprecated|Uncaught)\b.*\Z",
    re.IGNORECASE | re.DOTALL,
)


def strip_eval_error(output: str) -> str:
    """Drop the PHP error appended by ``eval(system(...))`` wrappers."""
    output = _EVAL_ERROR_SUFFIX.sub("", output)
    output = _PLAIN_EVAL_ERROR_SUFFIX.sub("", output)
    return output.rstrip("\r\n")


def format_transport_error(exc: Exception) -> str:
    """Turn common TLS/transport errors into actionable Chinese messages."""
    message = f"{type(exc).__name__}: {exc}"
    upper = message.upper()
    if "CERTIFICATE_VERIFY_FAILED" in upper:
        return (
            "HTTPS 证书校验失败：目标证书不受信任。"
            "自签名证书需要导入系统信任，或本地测试请使用 http"
        )
    if "SSL" in upper or "TLS" in upper:
        return (
            "HTTPS/TLS 握手失败：目标端口可能未启用 HTTPS，"
            "或代理/证书配置不正确"
        )
    return message


def is_encrypted_response(content: bytes) -> bool:
    """Whether the body starts with the generated shell's fake ZIP header."""
    return content.startswith(_RESPONSE_HEADER)


def _inflate_raw(data: bytes) -> bytes | None:
    """Inflate a raw DEFLATE stream, or return None if it is invalid."""
    try:
        inflater = zlib.decompressobj(-zlib.MAX_WBITS)
        result = inflater.decompress(data)
        if not inflater.eof:
            return None
        return result + inflater.flush()
    except zlib.error:
        return None


def decode_encrypted_response(content: bytes) -> bytes:
    """Undo the outer gzip and inflate the fixed-offset raw DEFLATE."""
    if not is_encrypted_response(content):
        return content
    payload = content[len(_RESPONSE_HEADER):]
    if payload.endswith(_RESPONSE_TAIL):
        payload = payload[:-len(_RESPONSE_TAIL)]
    try:
        frame = gzip.decompress(payload)
    except (OSError, EOFError, zlib.error):
        return content

    if _RESPONSE_OFFSET >= len(frame):
        return content

    result = _inflate_raw(frame[_RESPONSE_OFFSET:])
    return content if result is None else result


def decode_body(content: bytes) -> str:
    for encoding in ("utf-8", "gbk"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("latin-1")

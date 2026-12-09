"""Request encryption chains shared by generated WebShell clients."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from dataclasses import dataclass

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from domain.configs import CHAIN_ALGORITHMS, CHAIN_ENCRYPTIONS

_STANDARD_B64 = (
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
)


@dataclass(frozen=True, slots=True)
class CryptoStep:
    algorithm: str
    parameter: str = ""


PARAMETERLESS_ALGORITHMS = frozenset({"Base64URL", "Base36", "Hex"})


def parse_crypto_chain(raw: str | list | None) -> list[CryptoStep]:
    if not raw:
        return []
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError) as exc:
        raise ValueError(f"加密链配置不是有效 JSON：{exc}") from exc
    if not isinstance(data, list):
        raise ValueError("加密链配置必须是数组")
    chain: list[CryptoStep] = []
    for item in data:
        if not isinstance(item, dict):
            raise ValueError("加密链步骤格式无效")
        algorithm = str(item.get("algorithm", "")).strip()
        parameter = str(item.get("parameter", ""))
        chain.append(CryptoStep(algorithm, parameter))
    return chain


def _aes_key(parameter: str) -> bytes:
    if len(parameter) == 16:
        key_text = parameter
    else:
        key_text = hashlib.md5(parameter.encode("utf-8")).hexdigest()[:16]
    key = key_text.encode("latin-1", errors="replace")
    return key[:16].ljust(16, b"\0")


def _aes_encrypt(data: bytes, parameter: str) -> bytes:
    padder = padding.PKCS7(128).padder()
    padded = padder.update(data) + padder.finalize()
    cipher = Cipher(
        algorithms.AES(_aes_key(parameter)), modes.CBC(b"\0" * 16)
    )
    encryptor = cipher.encryptor()
    return encryptor.update(padded) + encryptor.finalize()


def _aes_gcm_encrypt(data: bytes, parameter: str) -> bytes:
    """AES-256-GCM: return raw nonce + ciphertext + tag."""
    key = hashlib.sha256(parameter.encode("utf-8")).digest()
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(key).encrypt(nonce, data, None)


def _xor_transform(data: bytes, key: str) -> bytes:
    key_bytes = key.encode("latin-1", errors="replace")
    if not key_bytes:
        raise ValueError("XOR 密钥不能为空")
    return bytes(
        value ^ key_bytes[index % len(key_bytes)]
        for index, value in enumerate(data)
    )


def _base64_encrypt(data: bytes, alphabet: str) -> bytes:
    encoded = base64.b64encode(data)
    if len(alphabet) != 64:
        return encoded
    return encoded.translate(
        bytes.maketrans(
            _STANDARD_B64.encode("ascii"), alphabet.encode("ascii")
        )
    )


def _base64url_encrypt(data: bytes) -> bytes:
    """Unpadded URL-safe base64 ASCII."""
    return base64.urlsafe_b64encode(data).rstrip(b"=")


_B36_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyz"
_B36_LENGTH_CHARS = 4
_B36_CHUNK_BYTES = 5
_B36_CHUNK_CHARS = 8
_B36_MAX_BYTES = 36 ** _B36_LENGTH_CHARS - 1


def _base36_number(value: int) -> str:
    if value == 0:
        return "0"
    digits: list[str] = []
    while value:
        value, remainder = divmod(value, 36)
        digits.append(_B36_ALPHABET[remainder])
    return "".join(reversed(digits))


def _hex_encrypt(data: bytes) -> bytes:
    """Encode bytes as lowercase hexadecimal ASCII."""
    return data.hex().encode("ascii")


def _base36_encrypt(data: bytes) -> bytes:
    """Encode bytes as base36: 4-char length prefix + 8 chars per 5 bytes."""
    length = len(data)
    if length > _B36_MAX_BYTES:
        raise ValueError("Base36 单次数据过长")
    parts = [_base36_number(length).rjust(_B36_LENGTH_CHARS, "0")]
    for index in range(0, length, _B36_CHUNK_BYTES):
        chunk = data[index : index + _B36_CHUNK_BYTES]
        if len(chunk) < _B36_CHUNK_BYTES:
            chunk += b"\x00" * (_B36_CHUNK_BYTES - len(chunk))
        value = int.from_bytes(chunk, "big")
        parts.append(
            _base36_number(value).rjust(_B36_CHUNK_CHARS, "0")
        )
    return "".join(parts).encode("ascii")


def encrypt_chain(
    data: bytes,
    chain: list[CryptoStep],
    connection_password: str,
) -> bytes:
    """Apply the configured chain in the order the server expects."""
    result = data
    for step in chain:
        if step.algorithm == "AES-CBC":
            parameter = step.parameter.strip() or connection_password
            result = _aes_encrypt(result, parameter)
        elif step.algorithm == "AES-256-GCM":
            parameter = step.parameter.strip() or connection_password
            result = _aes_gcm_encrypt(result, parameter)
        elif step.algorithm == "XOR":
            result = _xor_transform(result, step.parameter.strip())
        elif step.algorithm == "Base64":
            result = _base64_encrypt(result, step.parameter.strip())
        elif step.algorithm == "Base64URL":
            result = _base64url_encrypt(result)
        elif step.algorithm == "Base36":
            result = _base36_encrypt(result)
        elif step.algorithm == "Hex":
            result = _hex_encrypt(result)
        else:
            raise ValueError(f"不支持的加密算法：{step.algorithm}")
    return result


def _validate_base64_alphabet(index: int, parameter: str) -> None:
    if not parameter:
        return
    if (
        len(parameter) != 64
        or len(set(parameter)) != 64
        or any(ord(char) > 127 for char in parameter)
        or "=" in parameter
    ):
        raise ValueError(
            f"加密链第 {index} 步（Base64）字符表必须为 "
            "64 个互不相同的 ASCII 字符，且不能包含 ="
        )


def validate_chain(
    chain: list[CryptoStep], default_password: str | None = None
) -> None:
    """Validate algorithms, parameters and the trailing encoding step.

    AES steps may leave the parameter blank when ``default_password`` is a
    non-empty string (the connection password is used instead). Pass ``None``
    to accept a blank AES parameter without checking.
    """
    for index, step in enumerate(chain, 1):
        algorithm = step.algorithm.strip()
        parameter = step.parameter.strip()
        if algorithm not in CHAIN_ALGORITHMS:
            raise ValueError(
                f"加密链第 {index} 步算法无效：{step.algorithm}"
            )
        if algorithm in PARAMETERLESS_ALGORITHMS:
            continue
        if algorithm == "XOR":
            if not parameter:
                raise ValueError(f"加密链第 {index} 步（XOR）缺少密钥")
        elif algorithm == "Base64":
            _validate_base64_alphabet(index, parameter)
        elif (
            default_password is not None
            and not default_password.strip()
            and not parameter
        ):
            raise ValueError(
                f"加密链第 {index} 步（{algorithm}）缺少参数"
            )
    if chain and chain[-1].algorithm.strip() in CHAIN_ENCRYPTIONS:
        raise ValueError(
            "加密链最后一步不能是加密算法，请追加一个编码步骤"
        )

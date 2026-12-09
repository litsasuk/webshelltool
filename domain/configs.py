"""Configuration data classes shared across layers."""

from __future__ import annotations

from dataclasses import dataclass, field

APP_NAME = "WebShell Manager"
APP_VERSION = "0.1.0"
SETTINGS_ORG = "webshelltool"
SETTINGS_APP = APP_NAME

PARAMETER_NAME = "metadata"
CHAIN_ENCRYPTIONS = ("AES-CBC", "AES-256-GCM", "XOR")
CHAIN_ENCODINGS = ("Base64", "Base64URL", "Base36", "Hex")
CHAIN_ALGORITHMS = (*CHAIN_ENCRYPTIONS, *CHAIN_ENCODINGS)
COMMUNICATION_MODES = ("POST", "GET", "JSON", "COOKIE", "RAW", "JWT")


@dataclass(slots=True)
class PacketSettings:
    preset: str = "自定义"
    accept: str = ""
    user_agent: str = ""
    content_type: str = ""
    custom_headers: list[tuple[str, str]] = field(default_factory=list)
    query_params: list[tuple[str, str]] = field(default_factory=list)
    body_params: list[tuple[str, str]] = field(default_factory=list)
    delay_min_ms: str = "0"
    delay_max_ms: str = "0"
    heartbeat_enabled: bool = False
    heartbeat_min_seconds: str = "60"
    heartbeat_max_seconds: str = "120"


@dataclass(slots=True)
class EncryptionStep:
    algorithm: str
    parameter: str = ""


@dataclass(slots=True)
class GeneratorConfig:
    language: str = "PHP"
    communication: str = "POST"
    payload_name: str = "simple"
    payload_code: str | None = None
    encryption_chain: list[EncryptionStep] = field(default_factory=list)
    encrypt_request: bool = False
    response_encryption: str = "none"
    use_session: bool = False
    keep_alive: bool = False
    connection_password: str = PARAMETER_NAME
    response_code: int = 200


class SettingsValidationError(ValueError):
    def __init__(self, field_name: str, message: str) -> None:
        super().__init__(message)
        self.field_name = field_name
        self.message = message


@dataclass(slots=True)
class ProxySettings:
    enabled: bool = False
    host: str = "127.0.0.1"
    port: int = 8080
    auth_enabled: bool = False
    username: str = ""
    password: str = ""


@dataclass(slots=True)
class LogSettings:
    enabled: bool = True
    level: str = "INFO"
    retention_days: int = 14
    path: str = ""


@dataclass(slots=True)
class AppSettings:
    proxy: ProxySettings = field(default_factory=ProxySettings)
    log: LogSettings = field(default_factory=LogSettings)

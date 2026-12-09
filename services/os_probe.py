"""Session probing and remote OS detection through a WebShell client."""

from __future__ import annotations

from clients import ShellResult, WebShellClient, client_for_asset
from domain.models import Asset
from domain.shell_utils import parse_username

_PROBE_TIMEOUT = 15.0
_USER_COMMAND = "whoami"


def probe_client(
    asset: Asset, timeout: float = 8.0
) -> tuple[WebShellClient, str, str, ShellResult]:
    """Connect, then try command mode followed by eval mode.

    Returns ``(client, mode, username, result)``. Raises ``RuntimeError`` with
    a user-facing message when neither mode can identify the remote user.
    """
    direct = client_for_asset(
        asset, timeout=timeout, payload_mode="command"
    )
    direct_result = direct.run_command(_USER_COMMAND)
    if direct_result.status_code is None:
        raise RuntimeError(
            direct_result.error or "无法连接目标 WebShell"
        )
    username = parse_username(direct_result.output)
    if username:
        return direct, "command", username, direct_result

    eval_client = client_for_asset(
        asset, timeout=timeout, payload_mode="eval"
    )
    eval_result = eval_client.run_command(_USER_COMMAND)
    if eval_result.status_code is None:
        raise RuntimeError(eval_result.error or "无法连接目标 WebShell")
    username = parse_username(eval_result.output)
    if not username:
        raise RuntimeError(
            "已建立 HTTP 连接，但无法获取远端用户名；"
            "请确认一句话木马会执行命令参数或支持 eval"
        )
    return eval_client, "eval", username, eval_result


def detect_platform(client: WebShellClient) -> str:
    """Return ``windows`` or ``posix`` for an established WebShell client."""
    try:
        result = client.run_command("cmd /c ver", timeout=_PROBE_TIMEOUT)
    except Exception:
        return "posix"
    return "windows" if "windows" in result.output.lower() else "posix"


def _clean_line(output: str) -> str:
    for raw_line in output.splitlines():
        line = raw_line.strip().lstrip("\ufeff")
        if not line:
            continue
        lowered = line.lower()
        if lowered.startswith(
            ("warning:", "notice:", "deprecated:", "<", "sh:", "bash:")
        ):
            continue
        if "command not found" in lowered:
            continue
        if any(
            token in lowered
            for token in (
                "not recognized",
                "get-ciminstance",
                "at line:",
                "categoryinfo",
                "fullyqualifiederrorid",
            )
        ):
            continue
        if lowered.startswith("microsoft "):
            line = line[len("Microsoft ") :]
        return line.strip().strip("\"'")[:160]
    return ""


def _windows_os(client: WebShellClient) -> str:
    try:
        result = client.run_command("cmd /c ver", timeout=_PROBE_TIMEOUT)
        return _clean_line(result.output)
    except Exception:
        return ""


def _posix_os(client: WebShellClient) -> str:
    try:
        result = client.run_command(
            "cat /etc/os-release", timeout=_PROBE_TIMEOUT
        )
    except Exception:
        result = None
    if result is not None:
        values: dict[str, str] = {}
        for raw_line in result.output.splitlines():
            line = raw_line.strip()
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key] = value.strip().strip("\"'")
        pretty = values.get("PRETTY_NAME", "")
        if pretty:
            return pretty[:160]
        name = values.get("NAME", "")
        version = values.get("VERSION", "")
        if name:
            return (f"{name} {version}".strip())[:160]
    try:
        result = client.run_command("uname -srm", timeout=_PROBE_TIMEOUT)
        return _clean_line(result.output)
    except Exception:
        return ""


def probe_os(client: WebShellClient, platform: str | None = None) -> str:
    """Return a human-readable remote OS description, or an empty string."""
    platform = platform or detect_platform(client)
    if platform == "windows":
        return _windows_os(client)
    return _posix_os(client)

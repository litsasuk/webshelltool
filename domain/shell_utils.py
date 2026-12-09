"""Shared parsing and quoting helpers for shell-backed services."""

from __future__ import annotations

import re

_USERNAME_RE = re.compile(r"^[A-Za-z0-9._$@\\-]{1,128}$")
_WINDOWS_ID_RE = re.compile(r"^[A-Za-z0-9._$@\- ]+\\[A-Za-z0-9._$@\- ]{1,128}$")


def parse_username(output: str) -> str:
    """Return a plausible remote username from ``whoami`` output."""
    for raw_line in output.splitlines():
        line = raw_line.strip().lstrip("\ufeff")
        if not line:
            continue
        lowered = line.lower()
        if lowered.startswith(
            ("warning:", "notice:", "deprecated:", "<", "sh:", "bash:", "whoami:")
        ):
            continue
        if (
            "<br" in lowered
            or "command not found" in lowered
            or "shell_exec(" in lowered
            or "system(" in lowered
            or lowered == "whoami"
        ):
            continue
        if _USERNAME_RE.fullmatch(line) or _WINDOWS_ID_RE.fullmatch(line):
            return line
    return ""


def parse_path(output: str) -> str:
    """Return the last plausible absolute POSIX or Windows path."""
    lines = [line.strip().lstrip("\ufeff") for line in output.splitlines()]
    for path in reversed([line for line in lines if line]):
        path = path.strip("\"'")
        is_posix = path.startswith("/")
        is_windows = (
            len(path) >= 3 and path[1] == ":" and path[2] in ("\\", "/")
        ) or path.startswith("\\\\")
        if is_posix or is_windows:
            return path[:1024]
    return ""


def is_windows_identity(username: str) -> bool:
    return "\\" in username


def powershell_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def powershell_command(script: str) -> str:
    """Wrap a PowerShell script for direct execution through cmd.exe."""
    return f'powershell -NoProfile -NonInteractive -Command "{script}"'

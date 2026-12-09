"""Terminal interaction service.

The service owns remote-session state (client, username, working directory,
latency) and all WebShell command construction. It contains no Qt code and
reuses :mod:`clients` for every network request.
"""

from __future__ import annotations

import shlex
import threading
from dataclasses import dataclass
from enum import Enum
from urllib.parse import urlparse

from clients import ShellResult, WebShellClient
from domain.models import Asset
from domain.shell_utils import parse_path
from services.log_service import get_logger
from services.os_probe import probe_client, probe_os

_log = get_logger("terminal")

# Keep connection probes as standalone commands. Restricted eval one-liners
# may reject compound shell expressions such as `cmd1; cmd2` or `$(...)`.
_CWD_COMMAND = "pwd"
_CD_STATUS_PREFIX = "__C:"

HELP_TEXT = (
    "终端命令：\n"
    "  cd [目录]   切换远端工作目录（支持 ~、- 与相对路径）\n"
    "  clear      清屏，也可使用 Ctrl+L\n"
    "  exit       断开当前会话\n"
    "  help       显示本帮助\n"
    "其他输入通过 PHP WebShell 以非交互方式执行，"
    "不支持 vim/top 等全屏程序。\n"
)

COMMAND_HELP_TEXT = (
    "终端命令（命令直传模式）：\n"
    "  clear      清屏，也可使用 Ctrl+L\n"
    "  exit       断开当前会话\n"
    "  help       显示本帮助\n"
    "其他输入原样发送给目标 WebShell；cd 不会跨请求保持，"
    "需要时请组合在单条命令中，例如 cd /tmp && ls。\n"
    "不支持 vim/top 等全屏程序。\n"
)


class TerminalError(RuntimeError):
    """A terminal connection or command could not be executed."""


class CommandAction(str, Enum):
    OUTPUT = "output"
    CLEAR = "clear"
    DISCONNECT = "disconnect"
    HELP = "help"


@dataclass(slots=True)
class TerminalInfo:
    username: str
    cwd: str
    latency_ms: int
    os_info: str = ""


@dataclass(slots=True)
class CommandResult:
    action: CommandAction = CommandAction.OUTPUT
    output: str = ""
    error: str = ""
    elapsed_ms: int = 0
    transport_error: bool = False
    cwd_changed: bool = False


def _split_cd_result(output: str) -> tuple[int | None, str]:
    lines = output.rstrip("\r\n").splitlines()
    status: int | None = None
    if lines and lines[-1].startswith(_CD_STATUS_PREFIX):
        raw_status = lines.pop()[len(_CD_STATUS_PREFIX) :].strip()
        try:
            status = int(raw_status)
        except ValueError:
            status = None
    return status, "\n".join(lines).strip("\n")


class TerminalService:
    """Stateful terminal session for eval or command-pass-through shells."""

    def __init__(self, asset: Asset) -> None:
        self.asset = asset
        host = urlparse(asset.url).hostname or asset.url
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        self.host = host
        self._lock = threading.RLock()
        self._epoch = 0
        self._client: WebShellClient | None = None
        self._client_mode = "eval"
        self._username = ""
        self._cwd = ""
        self._previous_cwd = ""
        self._latency_ms: int | None = None
        self._connected = False

    # ---------- read-only state ----------
    @property
    def connected(self) -> bool:
        with self._lock:
            return self._connected

    @property
    def client_mode(self) -> str:
        with self._lock:
            return self._client_mode

    @property
    def username(self) -> str:
        with self._lock:
            return self._username

    @property
    def cwd(self) -> str:
        with self._lock:
            return self._cwd

    @property
    def latency_ms(self) -> int | None:
        with self._lock:
            return self._latency_ms

    @property
    def help_text(self) -> str:
        with self._lock:
            if self._client_mode == "command":
                return COMMAND_HELP_TEXT
            return HELP_TEXT

    @property
    def prompt(self) -> str:
        with self._lock:
            base = f"{self._username or '?'}@{self.host}"
            if self._cwd:
                return f"{base}:{self._cwd}$"
            return f"{base}$"

    # ---------- session lifecycle ----------
    def connect(self) -> TerminalInfo:
        """Probe the target with standalone commands and select a payload mode.

        Command-pass-through one-liners are tried first because that is the
        common `system($_POST['pass'])` / `shell_exec($_POST['pass'])` form.
        Eval-style one-liners are used as a fallback.
        """
        with self._lock:
            old_client = self._client
            self._epoch += 1
            epoch = self._epoch
            self._connected = False
            self._client = None
            self._client_mode = "eval"
            self._username = ""
            self._cwd = ""
            self._previous_cwd = ""
            self._latency_ms = None
        if old_client is not None:
            old_client.stop_traffic()

        try:
            client, mode, username, user_result = probe_client(self.asset)
        except Exception as exc:
            raise TerminalError(str(exc)) from exc

        cwd = ""
        elapsed_ms = user_result.elapsed_ms
        if "\\" not in username:
            try:
                cwd_result = client.run_command(_CWD_COMMAND)
            except Exception:
                cwd_result = None
            if cwd_result is not None and cwd_result.ok:
                cwd = parse_path(cwd_result.output)
                elapsed_ms += cwd_result.elapsed_ms

        try:
            os_info = probe_os(client)
        except Exception:
            os_info = ""

        with self._lock:
            if epoch != self._epoch:
                raise TerminalError("连接已取消")
            self._client = client
            self._client_mode = mode
            self._username = username
            self._cwd = cwd
            self._connected = True
            self._latency_ms = elapsed_ms
        _log.info(
            "终端连接 [%s]：模式=%s 用户=%s",
            self.asset.name,
            mode,
            username,
        )
        client.start_traffic()
        return TerminalInfo(username, cwd, elapsed_ms, os_info)

    def disconnect(self) -> None:
        with self._lock:
            client = self._client
            was_connected = self._connected
            self._epoch += 1
            self._connected = False
            self._client = None
            self._client_mode = "eval"
            self._username = ""
            self._cwd = ""
            self._previous_cwd = ""
            self._latency_ms = None
        if client is not None:
            client.stop_traffic()
        if was_connected:
            _log.info("终端断开 [%s]", self.asset.name)

    # ---------- commands ----------
    def execute(self, command: str) -> CommandResult:
        """Execute one terminal command.

        Local actions are represented by :class:`CommandAction`; remote
        commands and ``cd`` return their output in :class:`CommandResult`.
        """
        command = command.strip()
        if not command:
            return CommandResult()
        if command in ("clear", "cls"):
            return CommandResult(CommandAction.CLEAR)
        if command == "exit":
            self.disconnect()
            return CommandResult(CommandAction.DISCONNECT)
        if command == "help":
            return CommandResult(CommandAction.HELP, output=self.help_text)

        if self._client_mode == "command":
            return self._run_direct(command)

        parts = command.split(maxsplit=1)
        if parts[0] == "cd":
            argument = parts[1].strip() if len(parts) > 1 else ""
            return self._change_directory(argument)
        return self._run_remote(command)

    def _run_direct(self, command: str) -> CommandResult:
        client, _cwd, epoch = self._snapshot()
        _log.info("终端命令 [%s]：%s", self.asset.name, command)
        result = client.run_command(command)
        if not result.ok:
            return self._request_failure(result, epoch)
        with self._lock:
            if epoch == self._epoch:
                self._latency_ms = result.elapsed_ms
        return CommandResult(
            output=result.output,
            elapsed_ms=result.elapsed_ms,
        )

    def _snapshot(self) -> tuple[WebShellClient, str, int]:
        with self._lock:
            if not self._connected or self._client is None:
                raise TerminalError("当前会话尚未建立连接")
            return self._client, self._cwd, self._epoch

    def _run_remote(self, command: str) -> CommandResult:
        client, cwd, epoch = self._snapshot()
        _log.info("终端命令 [%s]：%s", self.asset.name, command)
        prefix = f"cd {shlex.quote(cwd)}&&" if cwd else ""
        script = f"{prefix}({command})2>&1"
        result = client.run_command(script)
        if not result.ok:
            return self._request_failure(result, epoch)
        with self._lock:
            if epoch == self._epoch:
                self._latency_ms = result.elapsed_ms
        return CommandResult(
            output=result.output,
            elapsed_ms=result.elapsed_ms,
        )

    def _change_directory(self, argument: str) -> CommandResult:
        client, cwd, epoch = self._snapshot()
        _log.info(
            "终端命令 [%s]：cd %s", self.asset.name, argument
        )
        with self._lock:
            previous_cwd = self._previous_cwd
        if argument == "-":
            if not previous_cwd:
                return CommandResult(error="cd: 没有可返回的上一目录")
            inner = f"cd -- {shlex.quote(previous_cwd)} && pwd"
        elif not argument:
            inner = "cd ~ && pwd"
        else:
            inner = f"cd -- {argument} && pwd"

        prefix = f"cd {shlex.quote(cwd)}&&" if cwd else ""
        script = f"{prefix}({inner})2>&1;echo \"{_CD_STATUS_PREFIX}$?\""
        result = client.run_command(script)
        if not result.ok:
            return self._request_failure(result, epoch)

        status, body = _split_cd_result(result.output)
        with self._lock:
            if epoch != self._epoch:
                raise TerminalError("会话已关闭")
            self._latency_ms = result.elapsed_ms
            if status == 0 and body:
                new_cwd = body.splitlines()[-1].strip()
                if new_cwd:
                    self._previous_cwd = self._cwd
                    self._cwd = new_cwd
                    return CommandResult(
                        elapsed_ms=result.elapsed_ms,
                        cwd_changed=True,
                    )
        return CommandResult(
            error=body.strip() or "cd: 无法切换到指定目录",
            elapsed_ms=result.elapsed_ms,
        )

    def _request_failure(self, result: ShellResult, epoch: int) -> CommandResult:
        error = result.error or "WebShell 返回错误"
        _log.warning("终端命令失败 [%s]：%s", self.asset.name, error)
        if result.status_code is None:
            with self._lock:
                client = None
                if epoch == self._epoch:
                    client = self._client
                    self._epoch += 1
                    self._connected = False
                    self._client = None
                    self._client_mode = "eval"
                    self._username = ""
                    self._cwd = ""
                    self._previous_cwd = ""
                    self._latency_ms = None
            if client is not None:
                client.stop_traffic()
            return CommandResult(
                error=error,
                elapsed_ms=result.elapsed_ms,
                transport_error=True,
            )
        return CommandResult(error=error, elapsed_ms=result.elapsed_ms)

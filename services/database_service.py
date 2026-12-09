"""Remote database management through a PHP WebShell.

The service runs command-line database clients on the target through
:mod:`clients`. Connection credentials stay in memory for the current run.
Supported clients: MySQL, PostgreSQL (psql), SQL Server (sqlcmd).
"""

from __future__ import annotations

import re
import shlex
import threading
from dataclasses import dataclass, field
from clients import ShellResult, WebShellClient
from domain.models import Asset
from domain.shell_utils import (
    is_windows_identity,
    powershell_command,
    powershell_quote,
)
from services.log_service import get_logger
from services.os_probe import detect_platform, probe_client, probe_os

DB_DEFAULT_PORTS = {"MySQL": 3306, "PostgreSQL": 5432, "SQL Server": 1433}

_CONNECT_TIMEOUT = 30.0
_QUERY_TIMEOUT = 120.0

_log = get_logger("database")


class DatabaseError(RuntimeError):
    """A remote database operation failed."""


@dataclass(slots=True, frozen=True)
class DatabaseConfig:
    db_type: str
    host: str
    port: int
    username: str
    password: str
    database: str = ""


@dataclass(slots=True)
class DatabaseConnectionInfo:
    mode: str
    platform: str
    username: str
    latency_ms: int
    os_info: str = ""


@dataclass
class QueryResult:
    columns: list[str] = field(default_factory=list)
    rows: list[list[object]] = field(default_factory=list)
    message: str = ""
    error: bool = False
    elapsed_ms: int = 0


def _one_line(sql: str) -> str:
    return " ".join(part.strip() for part in sql.splitlines() if part.strip())


def _unescape_mysql(value: str) -> str:
    if value == r"\N":
        return "NULL"
    return (
        value.replace(r"\\", "\\")
        .replace(r"\t", "\t")
        .replace(r"\n", "\n")
        .replace(r"\r", "\r")
        .replace(r"\0", "\0")
    )


class DatabaseService:
    """Run database-client commands through a WebShell session."""

    def __init__(self, asset: Asset) -> None:
        self.asset = asset
        self._state_lock = threading.RLock()
        self._op_lock = threading.RLock()
        self._epoch = 0
        self._client: WebShellClient | None = None
        self._mode = "eval"
        self._platform = "posix"
        self._config: DatabaseConfig | None = None
        self._connected = False

    # ---------- state ----------
    @property
    def connected(self) -> bool:
        with self._state_lock:
            return self._connected

    @property
    def mode(self) -> str:
        with self._state_lock:
            return self._mode

    @property
    def platform(self) -> str:
        with self._state_lock:
            return self._platform

    @property
    def config(self) -> DatabaseConfig | None:
        with self._state_lock:
            return self._config

    def disconnect(self) -> None:
        with self._state_lock:
            client = self._client
            self._epoch += 1
            self._connected = False
            self._client = None
            self._config = None
        if client is not None:
            client.stop_traffic()

    # ---------- connection ----------
    def connect(self, config: DatabaseConfig) -> DatabaseConnectionInfo:
        with self._state_lock:
            old_client = self._client
            self._epoch += 1
            epoch = self._epoch
            self._connected = False
            self._client = None
            self._config = None
        if old_client is not None:
            old_client.stop_traffic()

        try:
            client, mode, username, user_result = probe_client(self.asset)
        except Exception as exc:
            raise DatabaseError(str(exc)) from exc
        platform = (
            "windows"
            if is_windows_identity(username)
            else detect_platform(client)
        )
        test_db = config.database or self._default_database(config.db_type)
        test = self._run_sql(
            client,
            platform,
            config,
            test_db,
            "SELECT 1;",
            timeout=_CONNECT_TIMEOUT,
        )
        parsed = self._parse_output(config.db_type, test.output, test.elapsed_ms)
        if parsed.error:
            raise DatabaseError(parsed.message or "数据库连接失败")
        if test.status_code is None:
            raise DatabaseError(test.error or "无法连接目标数据库")
        if not test.output.strip():
            raise DatabaseError(
                "数据库连接失败：连接测试未返回任何数据，"
                "请检查账号、密码、数据库类型和客户端命令"
            )
        returned_one = (
            any(
                str(cell).strip() == "1"
                for row in parsed.rows
                for cell in row
            )
            or parsed.message.strip() == "1"
        )
        if not returned_one:
            detail = test.output.strip().replace("\n", " ")[:200]
            raise DatabaseError(
                "数据库连接失败：连接测试未返回预期结果"
                + (f"（{detail}）" if detail else "")
            )
        try:
            os_info = probe_os(client, platform)
        except Exception:
            os_info = ""

        with self._state_lock:
            if epoch != self._epoch:
                raise DatabaseError("连接已取消")
            self._client = client
            self._mode = mode
            self._platform = platform
            self._config = config
            self._connected = True
        _log.info(
            "数据库连接 [%s]：%s %s:%s 用户=%s",
            self.asset.name,
            config.db_type,
            config.host,
            config.port,
            config.username,
        )
        client.start_traffic()
        return DatabaseConnectionInfo(
            mode=mode,
            platform=platform,
            username=username,
            latency_ms=user_result.elapsed_ms + test.elapsed_ms,
            os_info=os_info,
        )

    @staticmethod
    def _default_database(db_type: str) -> str:
        if db_type == "PostgreSQL":
            return "postgres"
        if db_type == "SQL Server":
            return "master"
        return ""

    # ---------- command builders ----------
    @staticmethod
    def _build_command(
        platform: str,
        config: DatabaseConfig,
        database: str,
        sql: str,
    ) -> str:
        sql = _one_line(sql)
        db = database.strip()
        if platform == "windows":
            if config.db_type == "MySQL":
                args = (
                    "& mysql --protocol=TCP "
                    f"--host={powershell_quote(config.host)} "
                    f"--port={config.port} "
                    f"--user={powershell_quote(config.username)} "
                    "--batch --default-character-set=utf8mb4 "
                    f"--execute={powershell_quote(sql)}"
                )
                if db:
                    args += " " + powershell_quote(db)
                return powershell_command(
                    f"$env:MYSQL_PWD={powershell_quote(config.password)}; {args}"
                )
            if config.db_type == "PostgreSQL":
                args = (
                    "& psql -X -A "
                    f"-F {powershell_quote(chr(9))} "
                    "-P footer=off -v ON_ERROR_STOP=1 "
                    f"-h {powershell_quote(config.host)} "
                    f"-p {config.port} "
                    f"-U {powershell_quote(config.username)} "
                    f"-d {powershell_quote(db or 'postgres')} "
                    f"-c {powershell_quote(sql)}"
                )
                return powershell_command(
                    f"$env:PGPASSWORD={powershell_quote(config.password)}; {args}"
                )
            args = (
                "& sqlcmd "
                f"-S {powershell_quote(config.host + ',' + str(config.port))} "
                f"-U {powershell_quote(config.username)} "
                f"-P {powershell_quote(config.password)} "
                f"-d {powershell_quote(db or 'master')} "
                f"-W -s {powershell_quote(chr(9))} "
                f"-Q {powershell_quote(sql)}"
            )
            return powershell_command(args)

        if config.db_type == "MySQL":
            command = (
                f"env MYSQL_PWD={shlex.quote(config.password)} mysql "
                "--protocol=TCP "
                f"--host={shlex.quote(config.host)} "
                f"--port={config.port} "
                f"--user={shlex.quote(config.username)} "
                "--batch --default-character-set=utf8mb4 "
                f"--execute={shlex.quote(sql)}"
            )
            if db:
                command += " " + shlex.quote(db)
            return command + " 2>&1"
        if config.db_type == "PostgreSQL":
            command = (
                f"env PGPASSWORD={shlex.quote(config.password)} psql "
                "-X -A "
                f"-F {shlex.quote(chr(9))} "
                "-P footer=off -v ON_ERROR_STOP=1 "
                f"-h {shlex.quote(config.host)} "
                f"-p {config.port} "
                f"-U {shlex.quote(config.username)} "
                f"-d {shlex.quote(db or 'postgres')} "
                f"-c {shlex.quote(sql)}"
            )
            return command + " 2>&1"
        command = (
            "sqlcmd "
            f"-S {shlex.quote(config.host + ',' + str(config.port))} "
            f"-U {shlex.quote(config.username)} "
            f"-P {shlex.quote(config.password)} "
            f"-d {shlex.quote(db or 'master')} "
            f"-W -s {shlex.quote(chr(9))} "
            f"-Q {shlex.quote(sql)}"
        )
        return command + " 2>&1"

    # ---------- request ----------
    @staticmethod
    def _run_client(
        client: WebShellClient, command: str, timeout: float
    ) -> ShellResult:
        result = client.run_command(command, timeout=timeout)
        if result.status_code is None:
            raise DatabaseError(result.error or "WebShell 请求失败")
        if not result.ok and not result.output.strip():
            raise DatabaseError(result.error or f"HTTP {result.status_code}")
        return result

    def _snapshot(self) -> tuple[WebShellClient, str, DatabaseConfig, int]:
        with self._state_lock:
            if not self._connected or self._client is None or self._config is None:
                raise DatabaseError("数据库尚未连接")
            return self._client, self._platform, self._config, self._epoch

    def _run_sql(
        self,
        client: WebShellClient,
        platform: str,
        config: DatabaseConfig,
        database: str,
        sql: str,
        timeout: float,
    ) -> ShellResult:
        command = self._build_command(platform, config, database, sql)
        return self._run_client(client, command, timeout=timeout)

    def execute(self, sql: str, database: str = "") -> QueryResult:
        client, platform, config, epoch = self._snapshot()
        db = database or config.database or self._default_database(config.db_type)
        _log.info(
            "执行 SQL [%s/%s]：%s",
            self.asset.name,
            db or "默认",
            sql.replace("\n", " ")[:500],
        )
        with self._op_lock:
            try:
                result = self._run_sql(
                    client,
                    platform,
                    config,
                    db,
                    sql,
                    _QUERY_TIMEOUT,
                )
            except DatabaseError as exc:
                _log.warning(
                    "SQL 失败 [%s]：%s", self.asset.name, exc
                )
                return QueryResult(message=str(exc), error=True)
            with self._state_lock:
                if epoch != self._epoch:
                    return QueryResult(message="数据库连接已关闭", error=True)
            parsed = self._parse_output(
                config.db_type, result.output, result.elapsed_ms
            )
            if parsed.error:
                _log.warning(
                    "SQL 失败 [%s]：%s",
                    self.asset.name,
                    parsed.message[:300],
                )
            return parsed

    def list_databases(self) -> list[str]:
        config = self.config
        if config is None:
            raise DatabaseError("数据库尚未连接")
        if config.db_type == "MySQL":
            sql = "SHOW DATABASES;"
        elif config.db_type == "PostgreSQL":
            sql = (
                "SELECT datname FROM pg_database "
                "WHERE NOT datistemplate ORDER BY 1;"
            )
        else:
            sql = "SELECT name FROM sys.databases ORDER BY name;"
        result = self.execute(sql, self._default_database(config.db_type))
        if result.error:
            raise DatabaseError(result.message)
        return self._first_column(result)

    def list_tables(self, database: str) -> list[str]:
        config = self.config
        if config is None:
            raise DatabaseError("数据库尚未连接")
        if config.db_type == "MySQL":
            sql = "SHOW TABLES;"
        elif config.db_type == "PostgreSQL":
            sql = (
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname='public' ORDER BY 1;"
            )
        else:
            sql = "SELECT name FROM sys.tables ORDER BY name;"
        result = self.execute(sql, database)
        if result.error:
            raise DatabaseError(result.message)
        return self._first_column(result)

    @staticmethod
    def _first_column(result: QueryResult) -> list[str]:
        return [
            str(row[0]).strip()
            for row in result.rows
            if row and str(row[0]).strip()
        ]

    def select_for(self, table_name: str) -> str:
        config = self.config
        db_type = config.db_type if config is not None else "MySQL"
        if db_type == "MySQL":
            quoted = "`" + table_name.replace("`", "``") + "`"
            return f"SELECT * FROM {quoted} LIMIT 100;"
        if db_type == "SQL Server":
            quoted = "[" + table_name.replace("]", "]]") + "]"
            return f"SELECT TOP 100 * FROM {quoted};"
        quoted = '"' + table_name.replace('"', '""') + '"'
        return f"SELECT * FROM {quoted} LIMIT 100;"

    # ---------- result parser ----------
    @staticmethod
    def _parse_output(
        db_type: str, output: str, elapsed_ms: int
    ) -> QueryResult:
        text = output.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not text:
            return QueryResult(message="执行完成", elapsed_ms=elapsed_ms)

        lowered = text.lower()
        error_markers = (
            "error:",
            "fatal:",
            "psql: error",
            "mysql: [error]",
            "msg ",
            "sqlcmd: error",
            "command not found",
            "is not recognized as an internal or external command",
            "the system cannot find the path",
        )
        if any(marker in lowered for marker in error_markers):
            return QueryResult(message=text[:2000], error=True, elapsed_ms=elapsed_ms)

        lines: list[str] = []
        for raw_line in text.splitlines():
            line = raw_line.rstrip()
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith(("NOTICE:", "WARNING:", "mysql: [Warning]")):
                continue
            if re.fullmatch(r"-+(?:\t-+)*", stripped):
                continue
            if re.fullmatch(
                r"\(\d+ rows? affected\)|\d+ rows? affected", stripped, re.I
            ):
                continue
            lines.append(line)

        if not lines:
            return QueryResult(message="执行完成", elapsed_ms=elapsed_ms)
        if len(lines) == 1 and "\t" not in lines[0]:
            return QueryResult(message=lines[0], elapsed_ms=elapsed_ms)

        if "\t" in lines[0] or len(lines) > 1:
            columns = [part.strip() for part in lines[0].split("\t")]
            rows: list[list[object]] = []
            for line in lines[1:]:
                fields = line.split("\t")
                if len(fields) == 1 and len(columns) > 1:
                    fields = [fields[0]]
                fields = [
                    _unescape_mysql(value) if db_type == "MySQL" else value
                    for value in fields
                ]
                if len(fields) < len(columns):
                    fields += [""] * (len(columns) - len(fields))
                rows.append(list(fields[: len(columns)]))
            return QueryResult(columns=columns, rows=rows, elapsed_ms=elapsed_ms)
        return QueryResult(message=lines[0], elapsed_ms=elapsed_ms)

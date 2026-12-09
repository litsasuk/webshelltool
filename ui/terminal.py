"""虚拟终端页：基于 PHP WebShell 的 Termius 风格多标签终端。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import (
    QColor,
    QKeySequence,
    QPalette,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from domain.models import Asset
from repositories.asset_repository import AssetStore
from ui import theme
from ui.dialogs import choose_online_asset
from ui.tasks import Task, TaskRunner
from ui.widgets import (
    PlaceholderView,
    SessionTab,
    make_button,
    repolish,
)
from services.log_service import get_logger
from services.terminal_service import (
    CommandAction,
    CommandResult,
    TerminalInfo,
    TerminalService,
)

TERM_TEXT = "#D7E1EE"
TERM_DIM = "#7D8B9F"
TERM_GREEN = "#4ADE80"
TERM_RED = "#FF7B72"

_DEFAULT_SUBTITLE = "选择在线资产，或从资源管理打开终端，自动建立会话"


class TerminalView(QTextEdit):
    """内联终端视图：输出与当前命令输入共用一个文档。"""

    command_entered = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("TerminalOutput")
        self.setFrameShape(QFrame.NoFrame)
        self.setFont(theme.mono_font(12))
        self.document().setDocumentMargin(0)
        self.setLineWrapMode(QTextEdit.WidgetWidth)
        self.setUndoRedoEnabled(False)
        self.setAcceptDrops(False)
        self.setContextMenuPolicy(Qt.NoContextMenu)
        self.setCursorWidth(0)
        self.setFocusPolicy(Qt.StrongFocus)

        palette = self.palette()
        palette.setColor(QPalette.Text, QColor(TERM_TEXT))
        palette.setColor(QPalette.Base, QColor("#0B0F16"))
        self.setPalette(palette)

        self._interactive = False
        self._input_start = 0
        self._prompt = ""
        self._history: list[str] = []
        self._history_pos = 0
        self._text_format = QTextCharFormat()
        self._text_format.setForeground(QColor(TERM_TEXT))
        self._prompt_format = QTextCharFormat()
        self._prompt_format.setForeground(QColor(TERM_GREEN))

    @property
    def is_interactive(self) -> bool:
        return self._interactive

    def reset(self) -> None:
        self._interactive = False
        self.setCursorWidth(0)
        self._history.clear()
        self._history_pos = 0
        self.clear()

    def set_inactive(self) -> None:
        self._interactive = False
        self.setCursorWidth(0)

    def clear_screen(self, prompt: str) -> None:
        self.clear()
        self.show_prompt(prompt)

    def write(self, text: str, color: str = TERM_TEXT) -> None:
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.End)
        char_format = QTextCharFormat()
        char_format.setForeground(QColor(color))
        cursor.insertText(text, char_format)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def show_prompt(self, prompt: str) -> None:
        self._prompt = prompt
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(prompt + " ", self._prompt_format)
        self._input_start = cursor.position()
        self._interactive = True
        self.setCursorWidth(1)
        self.setTextCursor(cursor)
        self.setTextColor(QColor(TERM_TEXT))
        self._history_pos = len(self._history)
        self.ensureCursorVisible()

    def current_input(self) -> str:
        return self.document().toPlainText()[self._input_start:]

    def end_input(self) -> str:
        text = self.current_input()
        if self._interactive:
            self._finish_line()
        return text

    def _finish_line(self) -> None:
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.insertText("\n", self._text_format)
        self._interactive = False
        self.setCursorWidth(0)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def _submit(self) -> None:
        command = self.current_input()
        if command.strip() and (
            not self._history or self._history[-1] != command
        ):
            self._history.append(command)
        self._history_pos = len(self._history)
        self._finish_line()
        self.command_entered.emit(command)

    def _history_move(self, delta: int) -> None:
        if not self._history:
            return
        self._history_pos = max(0, min(len(self._history), self._history_pos + delta))
        text = (
            ""
            if self._history_pos == len(self._history)
            else self._history[self._history_pos]
        )
        cursor = self.textCursor()
        cursor.setPosition(self._input_start)
        cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        cursor.insertText(text, self._text_format)
        cursor.movePosition(QTextCursor.End)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def _ensure_editable(self) -> bool:
        cursor = self.textCursor()
        if cursor.hasSelection() and cursor.selectionStart() < self._input_start:
            return False
        if cursor.position() < self._input_start:
            cursor.movePosition(QTextCursor.End)
            self.setTextCursor(cursor)
            self.setTextColor(QColor(TERM_TEXT))
        return True

    def keyPressEvent(self, event) -> None:
        if not self._interactive:
            if event.matches(QKeySequence.Copy):
                super().keyPressEvent(event)
            return

        key = event.key()
        if key in (Qt.Key_Return, Qt.Key_Enter):
            self._submit()
            return
        if key == Qt.Key_Up:
            self._history_move(-1)
            return
        if key == Qt.Key_Down:
            self._history_move(1)
            return
        if key == Qt.Key_Home and not (event.modifiers() & Qt.ShiftModifier):
            cursor = self.textCursor()
            cursor.setPosition(self._input_start)
            self.setTextCursor(cursor)
            return
        if key == Qt.Key_L and event.modifiers() & Qt.ControlModifier:
            self.clear_screen(self._prompt)
            return
        if event.matches(QKeySequence.Copy):
            super().keyPressEvent(event)
            return

        if key in (Qt.Key_Backspace, Qt.Key_Delete):
            cursor = self.textCursor()
            if cursor.hasSelection():
                if cursor.selectionStart() < self._input_start:
                    return
            elif key == Qt.Key_Backspace and cursor.position() <= self._input_start:
                return
            elif key == Qt.Key_Delete and cursor.position() < self._input_start:
                return
            super().keyPressEvent(event)
            return

        if key == Qt.Key_Left:
            cursor = self.textCursor()
            if not cursor.hasSelection() and cursor.position() <= self._input_start:
                return
            super().keyPressEvent(event)
            cursor = self.textCursor()
            if not cursor.hasSelection() and cursor.position() < self._input_start:
                cursor.setPosition(self._input_start)
                self.setTextCursor(cursor)
            return

        if not self._ensure_editable():
            return
        super().keyPressEvent(event)

    def insertFromMimeData(self, source) -> None:
        if not self._interactive or not self._ensure_editable():
            return
        text = source.text().replace("\r", " ").replace("\n", " ")
        if not text:
            return
        cursor = self.textCursor()
        cursor.insertText(text, self._text_format)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def inputMethodEvent(self, event) -> None:
        if not self._interactive or not self._ensure_editable():
            event.ignore()
            return
        super().inputMethodEvent(event)


class TerminalTab(SessionTab):
    """终端会话标签：状态点 + 名称 + 关闭按钮。"""

    def __init__(self, asset: Asset, parent: QWidget | None = None) -> None:
        dot = QLabel()
        dot.setObjectName("TerminalStatusDot")
        dot.setFixedSize(8, 8)
        dot.setProperty("state", "offline")
        super().__init__(
            asset,
            object_name="TerminalTab",
            title_name="TerminalTabTitle",
            close_name="TerminalTabClose",
            dot=dot,
            close_tooltip="关闭标签页",
            parent=parent,
        )

    def set_state(self, state: str) -> None:
        self._dot.setProperty("state", state)
        repolish(self._dot)


class TerminalSession(QFrame):
    """Qt terminal surface; all session state lives in TerminalService."""

    state_changed = Signal()
    os_detected = Signal(str, str)

    def __init__(self, asset: Asset, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.asset = asset
        self._service = TerminalService(asset)
        self._connecting = False
        self._busy = False
        self._generation = 0
        self.setObjectName("TerminalScreen")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 12, 12)
        self._view = TerminalView()
        self._view.command_entered.connect(self._on_command)
        layout.addWidget(self._view)

    # ---------- 状态（从 service 读取） ----------
    @property
    def connected(self) -> bool:
        return self._service.connected

    @property
    def username(self) -> str:
        return self._service.username

    @property
    def cwd(self) -> str:
        return self._service.cwd

    @property
    def prompt_text(self) -> str:
        return self._service.prompt

    @property
    def state(self) -> str:
        if self._connecting:
            return "connecting"
        return "online" if self._service.connected else "offline"

    @property
    def status_text(self) -> str:
        kind = self.asset.shell_type.value
        if self._connecting:
            return f"{kind} · 正在连接…"
        if self._service.connected:
            user = f" · {self._service.username}" if self._service.username else ""
            activity = "命令执行中…" if self._busy else "已连接"
            return f"{kind}{user} · {activity}"
        return f"{kind} · 已断开"

    @property
    def latency_text(self) -> str:
        latency = self._service.latency_ms
        if self._service.connected and latency is not None:
            return f"{latency} ms"
        return "—"

    @property
    def action_text(self) -> str:
        if self._connecting:
            return "连接中…"
        return "断开" if self._service.connected else "重新连接"

    @property
    def action_enabled(self) -> bool:
        return not self._connecting

    @property
    def subtitle_text(self) -> str:
        if self._connecting:
            return f"正在连接：{self.asset.url}"
        if self._service.connected:
            return f"已连接：{self.asset.url}"
        return f"会话已断开：{self.asset.url}"

    # ---------- 连接流程 ----------
    def start_connect(self, reset: bool) -> None:
        self._generation += 1
        generation = self._generation
        self._service.disconnect()
        self._connecting = True
        self._busy = False
        if reset:
            self._view.reset()
        else:
            self._view.set_inactive()
        self._write(f"Connecting to {self._service.host}…\n", TERM_DIM)
        self.state_changed.emit()

        task = Task(self._service.connect, generation)
        task.signals.completed.connect(self._on_connect_completed)
        task.signals.failed.connect(self._on_connect_failed)
        TaskRunner.start(task)

    def _on_connect_completed(self, generation: int, info: TerminalInfo) -> None:
        if generation != self._generation or not self._connecting:
            return
        self._connecting = False
        self._write(
            f"[ok] PHP WebShell 已连接 · {info.latency_ms} ms\n",
            TERM_GREEN,
        )
        self._write(f"远端用户：{info.username}\n", TERM_TEXT)
        if info.cwd:
            self._write(f"工作目录：{info.cwd}\n\n", TERM_TEXT)
        self._view.show_prompt(self._service.prompt)
        if info.os_info:
            self.os_detected.emit(self.asset.id, info.os_info)
        self.state_changed.emit()

    def _on_connect_failed(self, generation: int, error: str) -> None:
        if generation != self._generation or not self._connecting:
            return
        self._connecting = False
        get_logger("terminal").warning(
            "终端连接失败 [%s]：%s", self.asset.name, error
        )
        self._write(f"[连接失败] {error}\n", TERM_RED)
        self.state_changed.emit()

    def toggle_connection(self) -> None:
        if self._connecting:
            return
        if self._service.connected:
            self._disconnect()
        else:
            self.start_connect(reset=False)

    def _disconnect(self) -> None:
        if not self._service.connected and not self._connecting:
            return
        self._mark_disconnected(write_closed=True)

    def _mark_disconnected(self, write_closed: bool) -> None:
        self._generation += 1
        self._service.disconnect()
        self._connecting = False
        self._busy = False
        self._view.end_input()
        if write_closed:
            self._write("\nConnection closed.\n", TERM_RED)
        self.state_changed.emit()

    def stop(self) -> None:
        self._generation += 1
        self._service.disconnect()
        self._connecting = False
        self._busy = False
        self._view.set_inactive()

    def focus_input(self) -> None:
        if self._service.connected and not self._busy:
            self._view.setFocus()

    # ---------- 命令执行 ----------
    def _on_command(self, command: str) -> None:
        if not self._service.connected or self._busy:
            return
        command = command.strip()
        if not command:
            self._view.show_prompt(self._service.prompt)
            return
        self._start_command(command)

    def _start_command(self, command: str) -> None:
        self._busy = True
        self.state_changed.emit()
        task = Task(
            lambda: self._service.execute(command), self._generation
        )
        task.signals.completed.connect(self._on_command_completed)
        task.signals.failed.connect(self._on_command_failed)
        TaskRunner.start(task)

    def _on_command_completed(self, generation: int, result: CommandResult) -> None:
        if generation != self._generation or not self._busy:
            return
        self._busy = False
        if result.transport_error:
            self._write(
                f"[请求失败] {result.error or 'WebShell 返回错误'}\n", TERM_RED
            )
            self._mark_disconnected(write_closed=False)
            return
        if result.error:
            self._write(result.error.rstrip() + "\n", TERM_RED)
            self.state_changed.emit()
            self._view.show_prompt(self._service.prompt)
            return

        if result.action is CommandAction.CLEAR:
            self._view.clear_screen(self._service.prompt)
        elif result.action is CommandAction.DISCONNECT:
            self._mark_disconnected(write_closed=True)
            return
        elif result.action is CommandAction.HELP:
            self._show_help()
            self._view.show_prompt(self._service.prompt)
        else:
            self._write_output(result.output)
            self._view.show_prompt(self._service.prompt)
        self.state_changed.emit()

    def _on_command_failed(self, generation: int, error: str) -> None:
        if generation != self._generation or not self._busy:
            return
        self._busy = False
        self._write(f"[请求失败] {error}\n", TERM_RED)
        self._mark_disconnected(write_closed=False)

    def _write_output(self, output: str) -> None:
        if not output:
            return
        if not output.endswith(("\n", "\r")):
            output += "\n"
        self._write(output, TERM_TEXT)

    def _show_help(self) -> None:
        self._write(self._service.help_text, TERM_DIM)

    def _write(self, text: str, color: str = TERM_TEXT) -> None:
        self._view.write(text, color)


class TerminalPage(QWidget):
    back_requested = Signal()

    def __init__(self, store: AssetStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._store = store
        self._sessions: dict[str, TerminalSession] = {}
        self._tabs: dict[str, TerminalTab] = {}
        self._active_id: str | None = None
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(TaskRunner.shutdown)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(3)
        title = QLabel("虚拟终端")
        title.setObjectName("PageTitle")
        self._subtitle = QLabel(_DEFAULT_SUBTITLE)
        self._subtitle.setObjectName("PageSubtitle")
        titles.addWidget(title)
        titles.addWidget(self._subtitle)
        header.addLayout(titles)
        header.addStretch(1)
        back_btn = make_button("←  资源管理", "ghost", 34)
        back_btn.clicked.connect(self.back_requested.emit)
        header.addWidget(back_btn)
        root.addLayout(header)

        self._content = QStackedWidget()
        self._empty_view = self._build_empty_view()
        self._shell = self._build_shell()
        self._content.addWidget(self._empty_view)
        self._content.addWidget(self._shell)
        self._content.setCurrentWidget(self._empty_view)
        root.addWidget(self._content, 1)

    # ---------- 界面构建 ----------
    def _build_empty_view(self) -> QWidget:
        view = PlaceholderView(
            "❯",
            "未连接会话",
            "选择在线资产，自动建立 WebShell 会话",
            "选择在线资产",
            "支持明文 PHP 命令直传 / eval 一句话木马 · 会话仅本次运行有效",
        )
        self._pick_btn = view.action_button
        self._pick_btn.clicked.connect(self._choose_online_asset)
        return view

    def _build_shell(self) -> QWidget:
        card = QFrame()
        card.setObjectName("TerminalCard")
        outer = QVBoxLayout(card)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        bar = QFrame()
        bar.setObjectName("TerminalBar")
        bar.setFixedHeight(44)
        bar_row = QHBoxLayout(bar)
        bar_row.setContentsMargins(10, 6, 12, 6)
        bar_row.setSpacing(8)

        self._tabs_layout = QHBoxLayout()
        self._tabs_layout.setSpacing(4)
        bar_row.addLayout(self._tabs_layout)

        self._add_btn = make_button("+", height=26)
        self._add_btn.setObjectName("TerminalAddTab")
        self._add_btn.setFixedWidth(26)
        self._add_btn.setToolTip("添加在线资产")
        self._add_btn.clicked.connect(self._choose_online_asset)
        bar_row.addWidget(self._add_btn)
        bar_row.addStretch(1)

        self._status_label = QLabel("")
        self._status_label.setObjectName("TerminalStatus")
        self._latency_label = QLabel("—")
        self._latency_label.setObjectName("TerminalMeta")
        self._latency_label.setFixedWidth(64)
        self._latency_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._action_btn = make_button("断开", height=26)
        self._action_btn.setObjectName("TerminalBarButton")
        self._action_btn.setFixedWidth(84)
        self._action_btn.clicked.connect(self._toggle_active)

        bar_row.addWidget(self._status_label)
        bar_row.addWidget(self._latency_label)
        bar_row.addWidget(self._action_btn)

        self._session_stack = QStackedWidget()
        self._session_stack.setObjectName("TerminalSessionStack")
        self._session_stack.setAttribute(Qt.WA_StyledBackground, True)

        outer.addWidget(bar)
        outer.addWidget(self._session_stack, 1)
        return card

    # ---------- 标签会话管理 ----------
    def _choose_online_asset(self) -> None:
        asset = choose_online_asset(self, self._store)
        if asset is not None:
            self.open_asset(asset)

    def open_asset(self, asset: Asset) -> None:
        existing = self._sessions.get(asset.id)
        if existing is not None:
            self._activate_tab(asset.id)
            if existing.state == "offline":
                existing.start_connect(reset=False)
            return

        tab = TerminalTab(asset)
        session = TerminalSession(asset)
        self._tabs[asset.id] = tab
        self._sessions[asset.id] = session
        self._tabs_layout.addWidget(tab)
        self._session_stack.addWidget(session)
        tab.clicked.connect(self._activate_tab)
        tab.close_requested.connect(self._close_tab)
        session.state_changed.connect(lambda aid=asset.id: self._on_session_state(aid))
        session.os_detected.connect(self._on_os_detected)

        self._content.setCurrentWidget(self._shell)
        session.start_connect(reset=True)
        self._activate_tab(asset.id)

    def _activate_tab(self, asset_id: str) -> None:
        session = self._sessions.get(asset_id)
        if session is None:
            return
        self._active_id = asset_id
        for tab_id, tab in self._tabs.items():
            tab.set_active(tab_id == asset_id)
        self._session_stack.setCurrentWidget(session)
        self._update_active_bar()
        if self.isVisible():
            session.focus_input()

    def _close_tab(self, asset_id: str) -> None:
        if asset_id not in self._sessions:
            return
        order = list(self._sessions)
        index = order.index(asset_id)
        session = self._sessions.pop(asset_id)
        tab = self._tabs.pop(asset_id)
        session.stop()
        self._session_stack.removeWidget(session)
        session.deleteLater()
        tab.setParent(None)
        tab.deleteLater()

        if not self._sessions:
            self._active_id = None
            self._content.setCurrentWidget(self._empty_view)
            self._subtitle.setText(_DEFAULT_SUBTITLE)
            return
        if self._active_id == asset_id:
            remaining = list(self._sessions)
            self._activate_tab(remaining[min(index, len(remaining) - 1)])

    def _toggle_active(self) -> None:
        if self._active_id is None:
            return
        session = self._sessions.get(self._active_id)
        if session is not None:
            session.toggle_connection()

    def _update_active_bar(self) -> None:
        session = self._sessions.get(self._active_id) if self._active_id else None
        if session is None:
            self._status_label.setText("")
            self._latency_label.setText("—")
            self._action_btn.setEnabled(False)
            self._subtitle.setText(_DEFAULT_SUBTITLE)
            return
        self._status_label.setText(session.status_text)
        self._latency_label.setText(session.latency_text)
        self._action_btn.setText(session.action_text)
        self._action_btn.setEnabled(session.action_enabled)
        self._subtitle.setText(session.subtitle_text)

    def _on_session_state(self, asset_id: str) -> None:
        session = self._sessions.get(asset_id)
        tab = self._tabs.get(asset_id)
        if session is None or tab is None:
            return
        tab.set_state(session.state)
        if asset_id == self._active_id:
            self._update_active_bar()
            if self.isVisible():
                session.focus_input()

    def _on_os_detected(self, asset_id: str, os_info: str) -> None:
        self._store.set_os_info(asset_id, os_info)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        session = self._sessions.get(self._active_id) if self._active_id else None
        if session is not None:
            session.focus_input()

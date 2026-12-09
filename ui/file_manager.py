"""文件管理页：远程目录树 + 在线预览/编辑器。"""

from __future__ import annotations

import ntpath
import posixpath
from pathlib import Path

from PySide6.QtCore import (
    QEvent,
    QRect,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QIcon,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QSplitter,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from domain.formatting import format_size
from domain.models import Asset, AssetStatus
from repositories.asset_repository import AssetStore
from ui import theme
from ui.dialogs import (
    ComboBox,
    ConfirmDialog,
    ErrorDialog,
    choose_online_asset,
)
from ui.tasks import Task, TaskRunner
from ui.widgets import (
    ElidedLabel,
    PlaceholderView,
    SessionTab,
    StatusDot,
    make_button,
    show_toast,
)
from services.file_service import FileEntry, FileService
from services.log_service import get_logger

_log = get_logger("files")

_LANGUAGES = {
    ".php": "PHP",
    ".js": "JavaScript",
    ".css": "CSS",
    ".html": "HTML",
    ".md": "Markdown",
    ".svg": "SVG",
    ".txt": "Text",
    ".json": "JSON",
}

_EXT_COLORS = {
    ".php": "#7C5CFF",
    ".js": "#F5B544",
    ".css": "#3B82F6",
    ".svg": "#F97316",
    ".md": "#94A3B8",
    ".txt": "#8FA0B8",
    ".html": "#EF6C4D",
    ".json": "#4ADE80",
}

_ICON_CACHE: dict[str, QIcon] = {}


def _folder_icon() -> QIcon:
    icon = _ICON_CACHE.get("folder")
    if icon is not None:
        return icon
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#E0A44A"))
    painter.drawRoundedRect(QRectF(6, 18, 52, 36), 8, 8)
    painter.drawRoundedRect(QRectF(6, 10, 26, 22), 6, 6)
    painter.end()
    icon = QIcon(pixmap)
    _ICON_CACHE["folder"] = icon
    return icon


def _file_icon(path: str) -> QIcon:
    ext = posixpath.splitext(path)[1].lower()
    key = f"file:{ext}"
    icon = _ICON_CACHE.get(key)
    if icon is not None:
        return icon

    color = QColor(_EXT_COLORS.get(ext, "#93A3B8"))
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)

    page = QPainterPath()
    page.moveTo(16, 6)
    page.lineTo(40, 6)
    page.lineTo(52, 18)
    page.lineTo(52, 58)
    page.lineTo(16, 58)
    page.closeSubpath()
    painter.drawPath(page)

    fold = QPainterPath()
    fold.moveTo(40, 6)
    fold.lineTo(40, 18)
    fold.lineTo(52, 18)
    fold.closeSubpath()
    painter.setBrush(QColor(255, 255, 255, 80))
    painter.drawPath(fold)

    painter.setPen(QPen(QColor(255, 255, 255, 110), 2))
    for y in (30, 38, 46):
        painter.drawLine(24, y, 44, y)
    painter.end()

    icon = QIcon(pixmap)
    _ICON_CACHE[key] = icon
    return icon


def _language_for(path: str) -> str:
    return _LANGUAGES.get(posixpath.splitext(path)[1].lower(), "Text")


class _LineNumberArea(QWidget):
    def __init__(self, editor: "CodeEditor") -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event) -> None:
        self._editor.paint_line_numbers(event)


class FileTree(QTreeWidget):
    """目录树：展开状态由文本中的 ▾/▸ 表示，不绘制原生分支区域。"""

    def drawBranches(self, painter, rect, index) -> None:
        pass


def _selected_row_color() -> QColor:
    colors = theme.palette()
    accent = QColor(colors["ACCENT"])
    card = QColor(colors["CARD"])
    ratio = 0.14
    return QColor(
        round(card.red() + (accent.red() - card.red()) * ratio),
        round(card.green() + (accent.green() - card.green()) * ratio),
        round(card.blue() + (accent.blue() - card.blue()) * ratio),
    )


class _FileTreeDelegate(QStyledItemDelegate):
    """自绘整行选中背景，避免分支区域的选中色块。"""

    def paint(self, painter, option, index) -> None:
        if option.state & QStyle.State_Selected:
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(_selected_row_color())
            painter.drawRoundedRect(option.rect.adjusted(0, 1, 0, -1), 6, 6)
            painter.restore()

            option = QStyleOptionViewItem(option)
            option.state &= ~QStyle.State_Selected
            option.palette.setColor(
                QPalette.Text, QColor(theme.palette()["NAV_ACTIVE_TEXT"])
            )
            option.palette.setColor(
                QPalette.WindowText, QColor(theme.palette()["NAV_ACTIVE_TEXT"])
            )
        super().paint(painter, option, index)


class CodeEditor(QPlainTextEdit):
    """带行号栏的纯文本代码编辑器。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        compact_line_numbers: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("CodeEditor")
        self.setFont(theme.mono_font(12))
        self._compact_line_numbers = compact_line_numbers
        self.document().setDocumentMargin(
            5 if compact_line_numbers else 8
        )
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self._line_numbers = _LineNumberArea(self)
        self.blockCountChanged.connect(self._update_line_number_width)
        self.updateRequest.connect(self._update_line_number_area)
        self._update_line_number_width()

    def line_number_area_width(self) -> int:
        digits = len(str(max(1, self.blockCount())))
        digit_width = self.fontMetrics().horizontalAdvance("9") * digits
        if self._compact_line_numbers:
            return 6 + digit_width + 3
        return 10 + digit_width

    def _update_line_number_width(self, *_args) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_line_number_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self._line_numbers.scroll(0, dy)
        else:
            self._line_numbers.update(0, rect.y(), self._line_numbers.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_line_number_width()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        contents = self.contentsRect()
        self._line_numbers.setGeometry(
            QRect(
                contents.left(),
                contents.top(),
                self.line_number_area_width(),
                contents.height(),
            )
        )

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.StyleChange:
            self._line_numbers.update()

    def paint_line_numbers(self, event) -> None:
        colors = theme.palette()
        painter = QPainter(self._line_numbers)
        painter.fillRect(
            event.rect(),
            QColor(
                colors["CARD"]
                if self._compact_line_numbers
                else colors["BG"]
            ),
        )
        if not self._compact_line_numbers:
            painter.setPen(QColor(colors["BORDER"]))
            painter.drawLine(
                self._line_numbers.width() - 1,
                event.rect().top(),
                self._line_numbers.width() - 1,
                event.rect().bottom(),
            )
        painter.setPen(QColor(colors["TEXT_FAINT"]))
        right_padding = 3 if self._compact_line_numbers else 8

        block = self.firstVisibleBlock()
        number = block.blockNumber()
        top = int(
            self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        )
        bottom = top + int(self.blockBoundingRect(block).height())
        height = self.fontMetrics().height()
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.drawText(
                    0,
                    top,
                    self._line_numbers.width() - right_padding,
                    height,
                    Qt.AlignRight,
                    str(number + 1),
                )
            block = block.next()
            top = bottom
            bottom = top + int(self.blockBoundingRect(block).height())
            number += 1
        painter.end()


class FileSession(QWidget):
    """Remote file browser/editor session; all remote state is runtime-only."""

    state_changed = Signal(str)
    os_detected = Signal(str, str)

    def __init__(self, asset: Asset, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.asset = asset
        self._files = FileService(asset)
        self._root = ""
        self._web_root = ""
        self._roots: list[str] = []
        self._connected = False
        self._connecting = False
        self._closed = False
        self._request_seq = 0
        self._callbacks: dict[int, tuple[object, object]] = {}
        self._read_seq = 0
        self._dir_items: dict[str, QTreeWidgetItem] = {}
        self._file_items: dict[str, QTreeWidgetItem] = {}
        self._loaded_dirs: set[str] = set()
        self._loading_dirs: set[str] = set()
        self._drafts: dict[str, str] = {}
        self._dirty: set[str] = set()
        self._cache: dict[str, str] = {}
        self._current_file: str | None = None
        self._loading = False
        self._saving = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(10)
        splitter.addWidget(self._build_browser())
        splitter.addWidget(self._build_editor())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([310, 900])
        root.addWidget(splitter, 1)

    # ---------- interface to page ----------
    @property
    def state(self) -> str:
        if self._connecting:
            return "connecting"
        return "online" if self._connected else "offline"

    @property
    def subtitle_text(self) -> str:
        if self._connecting:
            return f"正在连接：{self.asset.url}"
        if self._connected:
            return f"目标：{self.asset.url} · {self._root}"
        return f"连接失败：{self.asset.url}"

    def start(self) -> None:
        if self._connecting or self._connected or self._closed:
            return
        self._connecting = True
        self._count_label.setText("正在连接…")
        self.state_changed.emit("connecting")
        self._submit(self._connect_remote, self._on_connected, self._on_connect_failed)

    def stop(self) -> None:
        self._closed = True
        self._connected = False
        self._connecting = False
        self._read_seq += 1
        self._callbacks.clear()
        self._files.disconnect()

    # ---------- interface construction ----------
    def _build_browser(self) -> QWidget:
        pane = QFrame()
        pane.setObjectName("FileBrowserPane")
        pane.setMinimumWidth(270)
        layout = QVBoxLayout(pane)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(6)
        title = QLabel("远程目录")
        title.setObjectName("PaneTitle")
        top.addWidget(title)
        top.addStretch(1)
        self._refresh_btn = make_button("↻", "rowAction", 28)
        self._refresh_btn.setFixedWidth(30)
        self._refresh_btn.setToolTip("刷新当前目录树")
        self._refresh_btn.setEnabled(False)
        self._refresh_btn.clicked.connect(self._refresh_tree)
        top.addWidget(self._refresh_btn)
        layout.addLayout(top)

        nav = QHBoxLayout()
        nav.setSpacing(6)
        self._path_combo = ComboBox()
        self._path_combo.setEditable(True)
        self._path_combo.setInsertPolicy(QComboBox.NoInsert)
        self._path_combo.setFixedHeight(30)
        self._path_combo.setEnabled(False)
        self._path_combo.setToolTip(
            "输入或选择任意目录：Linux 根目录 /，Windows 可切换各盘符"
        )
        line_edit = self._path_combo.lineEdit()
        if line_edit is not None:
            line_edit.setPlaceholderText("输入目录，例如 / 或 C:\\")
            line_edit.returnPressed.connect(self._on_path_entered)
        self._path_combo.activated.connect(self._on_path_activated)
        self._up_btn = make_button("↑", "rowAction", 28)
        self._up_btn.setFixedWidth(30)
        self._up_btn.setToolTip("上一级目录")
        self._up_btn.setEnabled(False)
        self._up_btn.clicked.connect(self._go_up)
        nav.addWidget(self._path_combo, 1)
        nav.addWidget(self._up_btn)
        layout.addLayout(nav)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)
        self._upload_btn = make_button("↑  上传", "rowConnect", 28)
        self._upload_btn.setToolTip("上传本地文件到当前目录")
        self._upload_btn.setEnabled(False)
        self._upload_btn.clicked.connect(self._upload_file)
        self._download_btn = make_button("↓  下载", "rowAction", 28)
        self._download_btn.setEnabled(False)
        self._download_btn.setToolTip("下载当前打开的文件")
        self._download_btn.clicked.connect(self._download_current)

        self._delete_btn = make_button("×  删除", "rowDanger", 28)
        self._delete_btn.setEnabled(False)
        self._delete_btn.setToolTip("删除当前选中的文件")
        self._delete_btn.clicked.connect(self._delete_file)

        toolbar.addWidget(self._upload_btn)
        toolbar.addWidget(self._download_btn)
        toolbar.addWidget(self._delete_btn)
        toolbar.addStretch(1)
        layout.addLayout(toolbar)

        self._tree = FileTree()
        self._tree.setObjectName("FileTree")
        self._tree.setHeaderHidden(True)
        self._tree.setColumnCount(1)
        self._tree.setIndentation(14)
        self._tree.setIconSize(QSize(16, 16))
        self._tree.setUniformRowHeights(True)
        self._tree.setAnimated(True)
        self._tree.setExpandsOnDoubleClick(True)
        self._tree.setSelectionMode(QTreeWidget.SingleSelection)
        tree_palette = self._tree.palette()
        tree_palette.setColor(QPalette.Highlight, QColor(0, 0, 0, 0))
        self._tree.setPalette(tree_palette)
        self._tree.setItemDelegate(_FileTreeDelegate(self._tree))
        self._tree.currentItemChanged.connect(self._on_tree_current_changed)
        self._tree.itemExpanded.connect(self._on_item_expanded)
        self._tree.itemCollapsed.connect(self._update_dir_text)
        layout.addWidget(self._tree, 1)

        self._count_label = QLabel("未连接")
        self._count_label.setObjectName("PaneHint")
        layout.addWidget(self._count_label)
        return pane

    def _build_editor(self) -> QWidget:
        pane = QFrame()
        pane.setObjectName("EditorPane")
        outer = QVBoxLayout(pane)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QFrame()
        header.setObjectName("EditorHeader")
        header.setFixedHeight(52)
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(16, 8, 12, 8)
        header_row.setSpacing(10)

        self._file_icon_label = QLabel()
        self._file_icon_label.setFixedSize(20, 20)

        titles = QVBoxLayout()
        titles.setSpacing(1)
        self._file_name_label = QLabel("未选择文件")
        self._file_name_label.setObjectName("EditorFileName")
        self._file_path_label = ElidedLabel()
        self._file_path_label.setObjectName("EditorPath")
        self._file_path_label.setFont(theme.mono_font(10))
        self._file_path_label.setMinimumWidth(180)
        self._file_path_label.set_full_text("从左侧目录选择一个文件")
        titles.addWidget(self._file_name_label)
        titles.addWidget(self._file_path_label)

        self._lang_label = QLabel("")
        self._lang_label.setObjectName("EditorLang")
        self._lang_label.hide()
        self._dirty_label = QLabel("")
        self._dirty_label.setObjectName("EditorDirty")
        self._save_btn = make_button("保存", "primary", 30)
        self._save_btn.setFixedWidth(64)
        self._save_btn.setEnabled(False)
        self._save_btn.clicked.connect(self.save_current)

        header_row.addWidget(self._file_icon_label)
        header_row.addLayout(titles, 1)
        header_row.addWidget(self._lang_label)
        header_row.addWidget(self._dirty_label)
        header_row.addWidget(self._save_btn)
        outer.addWidget(header)

        self._editor_stack = QStackedWidget()
        self._editor_empty = self._build_editor_empty()
        self._editor = CodeEditor()
        self._editor.textChanged.connect(self._on_text_changed)
        self._editor.cursorPositionChanged.connect(self._update_cursor_status)
        self._editor_stack.addWidget(self._editor_empty)
        self._editor_stack.addWidget(self._editor)
        outer.addWidget(self._editor_stack, 1)

        status = QFrame()
        status.setObjectName("EditorStatusBar")
        status.setFixedHeight(28)
        status_row = QHBoxLayout(status)
        status_row.setContentsMargins(14, 4, 14, 4)
        status_row.setSpacing(12)
        self._cursor_label = QLabel("Ln 1, Col 1")
        self._cursor_label.setObjectName("EditorStatus")
        status_row.addWidget(self._cursor_label)
        status_row.addStretch(1)
        encoding = QLabel("UTF-8")
        encoding.setObjectName("EditorStatus")
        status_row.addWidget(encoding)
        note = QLabel("远程 WebShell 文件")
        note.setObjectName("EditorStatus")
        status_row.addWidget(note)
        outer.addWidget(status)
        return pane

    def _build_editor_empty(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addStretch(1)
        glyph = QLabel("▤")
        glyph.setObjectName("EmptyGlyph")
        glyph.setAlignment(Qt.AlignCenter)
        title = QLabel("未选择文件")
        title.setObjectName("EmptyTitle")
        title.setAlignment(Qt.AlignCenter)
        hint = QLabel("从左侧目录选择一个文件进行预览或编辑")
        hint.setObjectName("EmptyHint")
        hint.setAlignment(Qt.AlignCenter)
        layout.addWidget(glyph)
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addStretch(1)
        return page

    # ---------- task plumbing ----------
    def _submit(self, fn, on_success, on_error=None) -> None:
        self._request_seq += 1
        request_id = self._request_seq
        self._callbacks[request_id] = (on_success, on_error)
        task = Task(fn, request_id)
        task.signals.completed.connect(self._on_task_completed)
        task.signals.failed.connect(self._on_task_failed)
        TaskRunner.start(task)

    def _on_task_completed(self, request_id: int, result) -> None:
        callbacks = self._callbacks.pop(request_id, None)
        if callbacks is None or self._closed:
            return
        callback = callbacks[0]
        if callback is not None:
            callback(result)

    def _on_task_failed(self, request_id: int, error: str) -> None:
        callbacks = self._callbacks.pop(request_id, None)
        if callbacks is None or self._closed:
            return
        callback = callbacks[1]
        if callback is not None:
            callback(error)
        else:
            show_toast(self, error, "error")

    # ---------- connection ----------
    def _connect_remote(self):
        info = self._files.connect()
        roots = self._files.filesystem_roots()
        entries = self._files.list_directory(info.root)
        return info, roots, entries

    def _on_connected(self, payload) -> None:
        info, roots, entries = payload
        if self._closed:
            return
        self._root = info.root
        self._web_root = info.root
        self._roots = roots
        self._connecting = False
        self._connected = True
        self._populate_paths()
        self._build_root(info.root, entries, select_first=True)
        self._upload_btn.setEnabled(True)
        self._refresh_btn.setEnabled(True)
        self._path_combo.setEnabled(True)
        self._update_nav_state()
        if info.os_info:
            self.os_detected.emit(self.asset.id, info.os_info)
        self.state_changed.emit("online")
        show_toast(self, f"已连接：{self.asset.name}", "success")

    def _on_connect_failed(self, error: str) -> None:
        if self._closed:
            return
        _log.warning(
            "文件连接失败 [%s]：%s", self.asset.name, error
        )
        self._connecting = False
        self._connected = False
        self._count_label.setText("连接失败")
        self._path_combo.setEnabled(False)
        self._up_btn.setEnabled(False)
        self._clear_editor()
        self.state_changed.emit("offline")
        show_toast(self, f"文件连接失败：{error[:120]}", "error")

    def _populate_paths(self) -> None:
        self._path_combo.blockSignals(True)
        self._path_combo.clear()
        for root in self._roots:
            self._path_combo.addItem(root, root)
        if self._web_root and all(
            ntpath.normcase(root) != ntpath.normcase(self._web_root)
            for root in self._roots
        ):
            self._path_combo.addItem(self._web_root, self._web_root)
        self._path_combo.setEditText(self._root)
        self._path_combo.blockSignals(False)

    def _set_path_text(self, path: str) -> None:
        self._path_combo.blockSignals(True)
        index = self._path_combo.findData(path)
        if index >= 0:
            self._path_combo.setCurrentIndex(index)
        else:
            self._path_combo.setEditText(path)
        line_edit = self._path_combo.lineEdit()
        if line_edit is not None:
            line_edit.setCursorPosition(0)
        self._path_combo.setToolTip(
            f"当前目录：{path}\n输入或选择任意目录：Linux /，Windows 各盘符"
        )
        self._path_combo.blockSignals(False)

    def _on_path_activated(self, index: int) -> None:
        path = self._path_combo.itemData(index)
        if path:
            self._change_root(path)

    def _on_path_entered(self) -> None:
        path = self._path_combo.currentText().strip()
        if path:
            self._change_root(path)

    def _change_root(self, path: str) -> None:
        if not self._connected:
            return
        path = path.strip().strip("\"'")
        if not path:
            return
        if path == self._root:
            self._refresh_tree()
            return
        self._count_label.setText("正在打开目录…")
        self._submit(
            lambda p=path: (p, self._files.list_directory(p)),
            self._on_root_changed,
            self._on_root_failed,
        )

    def _on_root_changed(self, payload) -> None:
        root, entries = payload
        if self._closed:
            return
        self._build_root(root, entries, select_first=True)
        self._update_counts()
        self.state_changed.emit("online")

    def _on_root_failed(self, error: str) -> None:
        if self._closed:
            return
        self._set_path_text(self._root)
        self._update_counts()
        show_toast(self, f"打开目录失败：{error[:120]}", "error")

    def _go_up(self) -> None:
        if not self._connected or not self._root:
            return
        parent = self._files.parent(self._root)
        if parent and parent != self._root:
            self._change_root(parent)

    def _update_nav_state(self) -> None:
        self._path_combo.setEnabled(self._connected)
        parent = self._files.parent(self._root) if self._root else ""
        self._up_btn.setEnabled(
            self._connected and bool(parent) and parent != self._root
        )

    # ---------- directory tree ----------
    def _build_root(
        self,
        root: str,
        entries: list[FileEntry],
        select_first: bool,
    ) -> None:
        self._root = root
        tree = self._tree
        tree.blockSignals(True)
        tree.clear()
        self._dir_items.clear()
        self._file_items.clear()
        self._loaded_dirs.clear()
        self._loading_dirs.clear()

        root_item = QTreeWidgetItem([f"▾ {root}"])
        root_item.setIcon(0, _folder_icon())
        root_item.setToolTip(0, root)
        root_item.setData(0, Qt.UserRole, root)
        root_item.setData(0, Qt.UserRole + 1, True)
        root_item.setData(0, Qt.UserRole + 2, root)
        tree.addTopLevelItem(root_item)
        self._dir_items[root] = root_item
        self._loaded_dirs.add(root)

        for entry in entries:
            self._insert_entry(root_item, entry)
        root_item.setExpanded(True)
        tree.blockSignals(False)

        self._set_path_text(root)
        self._update_nav_state()
        self._update_counts()
        selected = None
        if select_first:
            selected = next(iter(self._file_items.values()), None)
        if selected is not None:
            tree.setCurrentItem(selected)
            tree.scrollToItem(selected)
        else:
            tree.setCurrentItem(root_item)

    def _insert_entry(
        self, parent_item: QTreeWidgetItem, entry: FileEntry
    ) -> QTreeWidgetItem:
        existing = (
            self._dir_items.get(entry.path)
            if entry.is_dir
            else self._file_items.get(entry.path)
        )
        if existing is not None:
            return existing
        if entry.is_dir:
            item = QTreeWidgetItem([f"▸ {entry.name}"])
            item.setIcon(0, _folder_icon())
            item.setChildIndicatorPolicy(
                QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator
            )
            item.setData(0, Qt.UserRole + 1, True)
            item.setData(0, Qt.UserRole + 2, entry.name)
            self._dir_items[entry.path] = item
        else:
            item = QTreeWidgetItem([entry.name])
            item.setIcon(0, _file_icon(entry.path))
            item.setData(0, Qt.UserRole + 1, False)
            item.setData(0, Qt.UserRole + 2, entry.name)
            self._file_items[entry.path] = item
        item.setToolTip(0, entry.path)
        item.setData(0, Qt.UserRole, entry.path)
        parent_item.addChild(item)
        return item

    def _on_item_expanded(self, item: QTreeWidgetItem | None) -> None:
        if item is None or not item.data(0, Qt.UserRole + 1):
            return
        self._update_dir_text(item)
        path = item.data(0, Qt.UserRole)
        if (
            not self._connected
            or not path
            or path in self._loaded_dirs
            or path in self._loading_dirs
        ):
            return
        self._loading_dirs.add(path)
        self._submit(
            lambda p=path: (p, self._files.list_directory(p)),
            self._on_directory_loaded,
            lambda error, p=path: self._on_directory_failed(p, error),
        )

    def _on_directory_loaded(self, payload) -> None:
        path, entries = payload
        self._loading_dirs.discard(path)
        if self._closed:
            return
        item = self._dir_items.get(path)
        if item is None:
            return
        self._loaded_dirs.add(path)
        item.takeChildren()
        for entry in entries:
            self._insert_entry(item, entry)
        item.setChildIndicatorPolicy(
            QTreeWidgetItem.ChildIndicatorPolicy.DontShowIndicatorWhenChildless
        )
        self._update_dir_text(item)
        self._update_counts()

    def _on_directory_failed(self, path: str, error: str) -> None:
        self._loading_dirs.discard(path)
        if self._closed:
            return
        show_toast(self, f"读取目录失败：{error[:120]}", "error")

    def _on_tree_current_changed(
        self, current: QTreeWidgetItem | None, _previous: QTreeWidgetItem | None
    ) -> None:
        self._update_delete_state()
        if current is None or current.data(0, Qt.UserRole + 1):
            return
        path = current.data(0, Qt.UserRole)
        if not path:
            return
        if path in self._drafts:
            self._show_file(path, self._drafts[path])
        elif path in self._cache:
            self._show_file(path, self._cache[path])
        else:
            self._load_file(path)

    def _update_dir_text(self, item: QTreeWidgetItem) -> None:
        name = item.data(0, Qt.UserRole + 2)
        if not name:
            return
        item.setText(0, f"{'▾' if item.isExpanded() else '▸'} {name}")

    def _target_directory(self) -> str:
        item = self._tree.currentItem()
        if item is None:
            return self._root
        path = item.data(0, Qt.UserRole)
        if not path:
            return self._root
        if item.data(0, Qt.UserRole + 1):
            return path
        return self._files.parent(path)

    def _update_counts(self) -> None:
        if self._connecting:
            self._count_label.setText("正在连接…")
            return
        if not self._connected:
            return
        files = len(self._file_items)
        dirs = max(0, len(self._dir_items) - 1)
        self._count_label.setText(
            f"已加载 {files} 个文件 · {dirs} 个目录"
        )

    # ---------- editor ----------
    def _load_file(self, path: str) -> None:
        self._read_seq += 1
        read_seq = self._read_seq
        self._current_file = path
        name = self._files.basename(path)
        self._loading = True
        self._editor.setPlaceholderText("正在读取远端文件…")
        self._editor.clear()
        self._loading = False
        self._editor_stack.setCurrentWidget(self._editor)
        self._file_name_label.setText(name)
        self._file_path_label.set_full_text(path)
        self._file_icon_label.setPixmap(_file_icon(path).pixmap(QSize(20, 20)))
        self._lang_label.setText(_language_for(path))
        self._lang_label.show()
        self._dirty_label.setText("读取中…")
        self._save_btn.setEnabled(False)
        self._download_btn.setEnabled(False)
        self._update_cursor_status()
        self._submit(
            lambda p=path: (p, self._files.read_text(p)),
            lambda payload, s=read_seq: self._on_file_loaded(payload, s),
            lambda error, p=path, s=read_seq: self._on_file_load_failed(p, s, error),
        )

    def _on_file_loaded(self, payload, read_seq: int) -> None:
        path, content = payload
        if (
            self._closed
            or read_seq != self._read_seq
            or self._current_file != path
        ):
            return
        self._cache[path] = content
        self._show_file(path, content)

    def _on_file_load_failed(self, path: str, read_seq: int, error: str) -> None:
        if (
            self._closed
            or read_seq != self._read_seq
            or self._current_file != path
        ):
            return
        _log.warning(
            "读取文件失败 [%s]：%s：%s",
            self.asset.name,
            path,
            error[:500],
        )
        if "预览上限" in error:
            self._loading = True
            self._editor.setPlaceholderText("文件超过预览上限，请使用下载")
            self._editor.clear()
            self._loading = False
            self._editor_stack.setCurrentWidget(self._editor)
            self._dirty_label.setText("文件过大")
            self._save_btn.setEnabled(False)
            self._download_btn.setEnabled(self._connected)
            self._update_delete_state()
            show_toast(self, "文件超过预览上限，请使用下载", "error")
            return

        self._clear_editor()
        name = self._files.basename(path)
        ErrorDialog(
            self,
            "读取文件失败",
            f"文件：{name}\n\n{error}",
        ).exec()

    def _show_file(self, path: str, content: str) -> None:
        self._current_file = path
        self._loading = True
        self._editor.setPlaceholderText("")
        self._editor.setPlainText(content)
        self._loading = False
        self._editor_stack.setCurrentWidget(self._editor)
        self._file_name_label.setText(self._files.basename(path))
        self._file_path_label.set_full_text(path)
        self._file_icon_label.setPixmap(_file_icon(path).pixmap(QSize(20, 20)))
        self._lang_label.setText(_language_for(path))
        self._lang_label.show()
        self._download_btn.setEnabled(self._connected)
        self._save_btn.setEnabled(self._connected and not self._saving)
        self._update_editor_header()
        self._update_cursor_status()
        self._update_delete_state()

    def _update_editor_header(self) -> None:
        if self._current_file is None:
            self._file_name_label.setText("未选择文件")
            self._file_path_label.set_full_text("从左侧目录选择一个文件")
            self._lang_label.hide()
            self._dirty_label.setText("")
            self._save_btn.setEnabled(False)
            return
        name = self._files.basename(self._current_file)
        dirty = self._current_file in self._dirty
        self._file_name_label.setText(("● " if dirty else "") + name)
        self._dirty_label.setText("未保存" if dirty else "")
        self._save_btn.setEnabled(self._connected and not self._saving)

    def _on_text_changed(self) -> None:
        if self._loading or self._current_file is None:
            return
        self._drafts[self._current_file] = self._editor.toPlainText()
        if self._current_file not in self._dirty:
            self._dirty.add(self._current_file)
            self._update_editor_header()

    def _update_cursor_status(self) -> None:
        cursor = self._editor.textCursor()
        self._cursor_label.setText(
            f"Ln {cursor.blockNumber() + 1}, Col {cursor.positionInBlock() + 1}"
        )

    def _clear_editor(self) -> None:
        self._current_file = None
        self._loading = True
        self._editor.setPlaceholderText("")
        self._editor.clear()
        self._loading = False
        self._editor_stack.setCurrentWidget(self._editor_empty)
        self._file_name_label.setText("未选择文件")
        self._file_path_label.set_full_text("从左侧目录选择一个文件")
        self._file_icon_label.clear()
        self._lang_label.hide()
        self._dirty_label.setText("")
        self._save_btn.setEnabled(False)
        self._download_btn.setEnabled(False)
        self._cursor_label.setText("Ln 1, Col 1")
        self._update_delete_state()

    def _update_delete_state(self) -> None:
        item = self._tree.currentItem()
        enabled = (
            self._connected
            and item is not None
            and not item.data(0, Qt.UserRole + 1)
            and item.data(0, Qt.UserRole) in self._file_items
        )
        self._delete_btn.setEnabled(bool(enabled))

    # ---------- save ----------
    def save_current(self) -> None:
        if (
            not self._connected
            or self._current_file is None
            or self._saving
        ):
            return
        path = self._current_file
        content = self._editor.toPlainText()
        self._saving = True
        self._save_btn.setEnabled(False)
        self._dirty_label.setText("保存中…")

        def write_remote():
            self._files.write_text(path, content)
            return path, content

        self._submit(
            write_remote,
            self._on_saved,
            lambda error, p=path: self._on_save_failed(p, error),
        )

    def _on_saved(self, payload) -> None:
        path, content = payload
        if self._closed:
            return
        self._saving = False
        self._cache[path] = content
        if self._current_file == path and self._editor.toPlainText() == content:
            self._drafts.pop(path, None)
            self._dirty.discard(path)
        self._update_editor_header()
        self._update_delete_state()
        show_toast(self, f"已保存 {self._files.basename(path)}", "success")

    def _on_save_failed(self, path: str, error: str) -> None:
        if self._closed:
            return
        self._saving = False
        self._update_editor_header()
        show_toast(
            self,
            f"保存 {self._files.basename(path)} 失败：{error[:120]}",
            "error",
        )

    # ---------- delete ----------
    def _delete_file(self) -> None:
        item = self._tree.currentItem()
        if (
            not self._connected
            or item is None
            or item.data(0, Qt.UserRole + 1)
        ):
            return
        path = item.data(0, Qt.UserRole)
        if path not in self._file_items:
            return

        name = self._files.basename(path)
        message = f"确定删除文件「{name}」？\n该文件将从远程目录中移除。"
        if path in self._dirty:
            message += "\n该文件有未保存的修改，删除后将丢失。"
        dialog = ConfirmDialog(
            self, title="删除文件", message=message, confirm_text="删除文件"
        )
        if dialog.exec() != QDialog.Accepted:
            return

        self._delete_btn.setEnabled(False)

        def delete_remote():
            self._files.delete_file(path)
            return path

        self._submit(
            delete_remote,
            self._on_deleted,
            lambda error, p=path: self._on_delete_failed(p, error),
        )

    def _on_deleted(self, path: str) -> None:
        if self._closed:
            return
        item = self._file_items.pop(path, None)
        if item is not None:
            parent = item.parent()
            if parent is not None:
                parent.removeChild(item)
        self._drafts.pop(path, None)
        self._dirty.discard(path)
        self._cache.pop(path, None)
        if self._current_file == path:
            self._clear_editor()
        self._update_counts()
        self._update_delete_state()
        show_toast(self, f"已删除 {self._files.basename(path)}", "success")

    def _on_delete_failed(self, path: str, error: str) -> None:
        self._update_delete_state()
        show_toast(
            self,
            f"删除 {self._files.basename(path)} 失败：{error[:120]}",
            "error",
        )

    # ---------- upload ----------
    def _upload_file(self) -> None:
        if not self._connected:
            return
        file_path, _ = QFileDialog.getOpenFileName(self, "选择要上传的文件")
        if not file_path:
            return
        try:
            data = Path(file_path).read_bytes()
        except OSError as exc:
            show_toast(self, f"读取本地文件失败：{exc}", "error")
            return
        target = self._target_directory()
        name = Path(file_path).name
        path = self._files.join(target, name)
        self._upload_btn.setEnabled(False)

        def upload_remote():
            self._files.write_bytes(path, data)
            return path, target, name

        self._submit(
            upload_remote,
            self._on_uploaded,
            lambda error, p=name: self._on_upload_failed(p, error),
        )

    def _on_uploaded(self, payload) -> None:
        path, target, name = payload
        if self._closed:
            return
        self._upload_btn.setEnabled(True)
        self._cache.pop(path, None)
        self._drafts.pop(path, None)
        self._dirty.discard(path)
        parent = self._dir_items.get(target)
        if parent is not None:
            item = self._insert_entry(
                parent,
                FileEntry(name=name, path=path, is_dir=False),
            )
            parent.setExpanded(True)
            self._tree.scrollToItem(item)
        if self._current_file == path:
            self._load_file(path)
        self._update_counts()
        show_toast(self, f"已上传 {name}", "success")

    def _on_upload_failed(self, name: str, error: str) -> None:
        self._upload_btn.setEnabled(self._connected)
        show_toast(self, f"上传 {name} 失败：{error[:120]}", "error")

    # ---------- download ----------
    def _download_current(self) -> None:
        if not self._connected or self._current_file is None:
            return
        path = self._current_file
        name = self._files.basename(path)
        target, _ = QFileDialog.getSaveFileName(self, "下载文件", name)
        if not target:
            return
        self._download_btn.setEnabled(False)
        self._download_btn.setText("下载中…")

        def download_remote():
            size = self._files.download_to_local(path, target)
            return path, size

        self._submit(
            download_remote,
            lambda payload: self._on_downloaded(payload, target),
            lambda error: self._on_download_failed(name, error),
        )

    def _on_downloaded(self, payload, target: str) -> None:
        path, size = payload
        self._download_btn.setText("↓  下载")
        if self._closed:
            return
        show_toast(
            self,
            f"已下载 {self._files.basename(path)}"
            f"（{format_size(size)}）到 {target}",
            "success",
        )
        self._download_btn.setEnabled(
            self._connected and self._current_file is not None
        )

    def _on_download_failed(self, name: str, error: str) -> None:
        self._download_btn.setText("↓  下载")
        self._download_btn.setEnabled(
            self._connected and self._current_file is not None
        )
        show_toast(self, f"下载 {name} 失败：{error[:120]}", "error")

    # ---------- refresh ----------
    def _refresh_tree(self) -> None:
        if not self._connected or not self._root:
            return
        current = self._current_file
        root = self._root
        self._submit(
            lambda: (root, self._files.list_directory(root)),
            lambda payload: self._on_refreshed(payload, current),
            lambda error: show_toast(
                self, f"刷新目录失败：{error[:120]}", "error"
            ),
        )

    def _on_refreshed(self, payload, current: str | None) -> None:
        root, entries = payload
        if self._closed:
            return
        self._cache.clear()
        self._build_root(root, entries, select_first=False)
        if current is not None and current in self._file_items:
            self._tree.setCurrentItem(self._file_items[current])
        elif current is not None:
            self._clear_editor()


class FileTargetTab(SessionTab):
    """文件管理目标标签：状态点 + 资产名 + 关闭按钮。"""

    def __init__(self, asset: Asset, parent: QWidget | None = None) -> None:
        super().__init__(
            asset,
            object_name="FileTargetTab",
            title_name="FileTargetTabTitle",
            close_name="FileTargetClose",
            dot=StatusDot(AssetStatus.UNKNOWN),
            close_tooltip="关闭目标",
            parent=parent,
        )

    def set_state(self, state: str) -> None:
        mapping = {
            "connecting": AssetStatus.CHECKING,
            "online": AssetStatus.ONLINE,
            "offline": AssetStatus.OFFLINE,
        }
        self._dot.set_state(mapping.get(state, AssetStatus.UNKNOWN))


class FileManagerPage(QWidget):
    def __init__(self, store: AssetStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._store = store
        self._sessions: dict[str, FileSession] = {}
        self._tabs: dict[str, FileTargetTab] = {}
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
        title = QLabel("文件管理")
        title.setObjectName("PageTitle")
        self._subtitle = QLabel("选择在线资产后浏览远程文件")
        self._subtitle.setObjectName("PageSubtitle")
        titles.addWidget(title)
        titles.addWidget(self._subtitle)
        header.addLayout(titles)
        header.addStretch(1)
        root.addLayout(header)

        self._content = QStackedWidget()
        self._empty_view = self._build_empty_view()
        self._shell = self._build_shell()
        self._content.addWidget(self._empty_view)
        self._content.addWidget(self._shell)
        self._content.setCurrentWidget(self._empty_view)
        root.addWidget(self._content, 1)

        self._save_shortcut = QShortcut(QKeySequence.Save, self)
        self._save_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self._save_shortcut.activated.connect(self._save_active)

    def _build_empty_view(self) -> QWidget:
        view = PlaceholderView(
            "▤",
            "未选择目标资产",
            "选择在线资产后，浏览远程目录并预览、编辑文件",
            "选择在线资产",
            "通过 WebShell 浏览、上传、下载并在线编辑远程文件",
        )
        self._pick_btn = view.action_button
        self._pick_btn.clicked.connect(self._choose_target)
        return view

    def _build_shell(self) -> QWidget:
        shell = QWidget()
        layout = QVBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        bar = QFrame()
        bar.setObjectName("FileTargetBar")
        bar.setFixedHeight(36)
        bar_row = QHBoxLayout(bar)
        bar_row.setContentsMargins(0, 2, 0, 2)
        bar_row.setSpacing(4)

        self._tabs_layout = QHBoxLayout()
        self._tabs_layout.setSpacing(4)
        bar_row.addLayout(self._tabs_layout)

        self._add_btn = make_button("+", height=26)
        self._add_btn.setObjectName("FileAddTarget")
        self._add_btn.setFixedWidth(26)
        self._add_btn.setToolTip("添加目标资产")
        self._add_btn.clicked.connect(self._choose_target)
        bar_row.addWidget(self._add_btn)
        bar_row.addStretch(1)

        self._session_stack = QStackedWidget()
        layout.addWidget(bar)
        layout.addWidget(self._session_stack, 1)
        return shell

    def _choose_target(self) -> None:
        asset = choose_online_asset(self, self._store)
        if asset is not None:
            self.open_asset(asset)

    def open_asset(self, asset: Asset) -> None:
        if asset.id in self._sessions:
            self._activate_tab(asset.id)
            return

        session = FileSession(asset)
        tab = FileTargetTab(asset)
        self._sessions[asset.id] = session
        self._tabs[asset.id] = tab
        self._tabs_layout.addWidget(tab)
        self._session_stack.addWidget(session)
        tab.clicked.connect(self._activate_tab)
        tab.close_requested.connect(self._close_tab)
        session.state_changed.connect(
            lambda state, aid=asset.id: self._on_session_state(aid, state)
        )
        session.os_detected.connect(self._on_os_detected)
        self._content.setCurrentWidget(self._shell)
        self._activate_tab(asset.id)
        session.start()

    def _activate_tab(self, asset_id: str) -> None:
        session = self._sessions.get(asset_id)
        if session is None:
            return
        self._active_id = asset_id
        for tab_id, tab in self._tabs.items():
            tab.set_active(tab_id == asset_id)
        self._session_stack.setCurrentWidget(session)
        self._subtitle.setText(session.subtitle_text)

    def _on_session_state(self, asset_id: str, state: str) -> None:
        tab = self._tabs.get(asset_id)
        if tab is not None:
            tab.set_state(state)
        session = self._sessions.get(asset_id)
        if session is not None and asset_id == self._active_id:
            self._subtitle.setText(session.subtitle_text)

    def _on_os_detected(self, asset_id: str, os_info: str) -> None:
        self._store.set_os_info(asset_id, os_info)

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
            self._subtitle.setText("选择在线资产后浏览远程文件")
            return
        if self._active_id == asset_id:
            remaining = list(self._sessions)
            self._activate_tab(remaining[min(index, len(remaining) - 1)])

    def _save_active(self) -> None:
        session = self._sessions.get(self._active_id) if self._active_id else None
        if session is not None:
            session.save_current()

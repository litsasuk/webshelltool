"""通用 UI 组件：状态标识、资产行、统计卡、空状态与 Toast。"""

from __future__ import annotations

import time

from PySide6.QtCore import (
    QEvent,
    QPauseAnimation,
    QPropertyAnimation,
    QSequentialAnimationGroup,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QCheckBox,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from domain.models import STATUS_TEXT, Asset, AssetStatus, ShellType
from ui.theme import mono_font


def forward_wheel_event(widget: QWidget, event) -> None:
    """把滚轮事件交给外层滚动区域，避免控件误响应。"""
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QAbstractScrollArea):
            QApplication.sendEvent(parent.viewport(), event)
            return
        parent = parent.parentWidget()
    event.ignore()


class CheckBox(QCheckBox):
    """Checkbox with an explicitly painted check mark."""

    def wheelEvent(self, event) -> None:
        forward_wheel_event(self, event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self.isChecked():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor("#FFFFFF"))
        pen.setWidthF(2.0)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        top = (self.height() - 16) // 2
        painter.drawLine(4, top + 8, 7, top + 11)
        painter.drawLine(7, top + 11, 12, top + 5)
        painter.end()


def repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def make_button(
    text: str,
    variant: str | None = None,
    height: int = 32,
    parent: QWidget | None = None,
) -> QPushButton:
    """统一的按钮工厂，复用样式变体、高度与手型光标设置。"""
    button = QPushButton(text, parent)
    if variant:
        button.setProperty("variant", variant)
    button.setFixedHeight(height)
    button.setCursor(Qt.PointingHandCursor)
    return button


def field_box(label_text: str, editor: QWidget) -> QWidget:
    """字段标签 + 编辑器的纵向组合，供各表单与对话框复用。"""
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(5)
    label = QLabel(label_text)
    label.setObjectName("FieldLabel")
    layout.addWidget(label)
    layout.addWidget(editor)
    return box


def pair_fields(
    layout: QVBoxLayout,
    left_label: str,
    left_editor: QWidget,
    right_label: str,
    right_editor: QWidget,
    spacing: int = 12,
) -> None:
    """在同一行放置两组 field_box。"""
    row = QHBoxLayout()
    row.setSpacing(spacing)
    row.addWidget(field_box(left_label, left_editor), 1)
    row.addWidget(field_box(right_label, right_editor), 1)
    layout.addLayout(row)


def titled_card(title: str) -> tuple[QFrame, QVBoxLayout]:
    """生成器/数据包页面共用的带标题卡片。"""
    card = QFrame()
    card.setObjectName("GeneratorCard")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(10)
    title_label = QLabel(title)
    title_label.setObjectName("GeneratorCardTitle")
    layout.addWidget(title_label)
    return card, layout


def show_error_label(label: QLabel, message: str) -> None:
    """表单错误提示的统一展示方式。"""
    label.setText(message)
    label.show()
    label.adjustSize()


def format_relative(timestamp: float | None) -> str:
    if not timestamp:
        return "—"
    delta = max(0, int(time.time() - timestamp))
    if delta < 10:
        return "刚刚"
    if delta < 60:
        return f"{delta} 秒前"
    if delta < 3600:
        return f"{delta // 60} 分钟前"
    if delta < 86400:
        return f"{delta // 3600} 小时前"
    return time.strftime("%m-%d %H:%M", time.localtime(timestamp))


class ElidedLabel(QLabel):
    """按可用宽度省略中间文本，完整内容放入 tooltip。"""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text = text
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        super().setText(text)
        self.setToolTip(text)

    def set_full_text(self, text: str) -> None:
        self._full_text = text
        self.setToolTip(text)
        self._apply_elide()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_elide()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.FontChange:
            self._apply_elide()

    def _apply_elide(self) -> None:
        metrics = self.fontMetrics()
        super().setText(metrics.elidedText(self._full_text, Qt.ElideRight, max(0, self.width())))


class StatusDot(QLabel):
    def __init__(self, status: AssetStatus, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StatusDot")
        self.setFixedSize(9, 9)
        self.set_state(status)

    def set_state(self, status: AssetStatus) -> None:
        self.setProperty("state", status.value)
        repolish(self)


class StatusPill(QLabel):
    def __init__(self, status: AssetStatus, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StatusPill")
        self.setFixedHeight(20)
        self.setAlignment(Qt.AlignCenter)
        self.set_state(status)

    def set_state(self, status: AssetStatus) -> None:
        self.setProperty("state", status.value)
        self.setText(STATUS_TEXT[status])
        repolish(self)


class TypeBadge(QLabel):
    def __init__(self, shell_type: ShellType, parent: QWidget | None = None) -> None:
        super().__init__(shell_type.value, parent)
        self.setObjectName("TypeBadge")
        self.setProperty("shell", shell_type.value)
        self.setFixedHeight(18)
        self.setAlignment(Qt.AlignCenter)


class StatCard(QFrame):
    def __init__(self, title: str, tone: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("StatCard")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(7)
        dot = QLabel()
        dot.setObjectName("CardDot")
        dot.setProperty("tone", tone)
        dot.setFixedSize(8, 8)
        title_label = QLabel(title)
        title_label.setObjectName("StatTitle")
        top.addWidget(dot)
        top.addWidget(title_label)
        top.addStretch(1)

        self._value = QLabel("0")
        self._value.setObjectName("StatValue")

        layout.addLayout(top)
        layout.addWidget(self._value)

    def set_value(self, value: int) -> None:
        self._value.setText(str(value))


class Toast(QLabel):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAlignment(Qt.AlignCenter)
        self.hide()

        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)

        self._pause = QPauseAnimation(1400)
        self._sequence = QSequentialAnimationGroup(self)
        self._sequence.addAnimation(self._fade(0.0, 1.0, 180))
        self._sequence.addAnimation(self._pause)
        self._sequence.addAnimation(self._fade(1.0, 0.0, 320))
        self._sequence.finished.connect(self.hide)

    def _fade(self, start: float, end: float, duration: int) -> QPropertyAnimation:
        animation = QPropertyAnimation(self._effect, b"opacity")
        animation.setDuration(duration)
        animation.setStartValue(start)
        animation.setEndValue(end)
        return animation

    def popup(self, text: str, tone: str = "default", duration_ms: int = 2200) -> None:
        self._sequence.stop()
        self.setText(text)
        self.setProperty("tone", tone)
        repolish(self)
        self.adjustSize()

        parent = self.parentWidget()
        if parent is not None:
            x = (parent.width() - self.width()) // 2
            y = parent.height() - self.height() - 26
            self.move(max(16, x), max(16, y))

        self._pause.setDuration(duration_ms)
        self._effect.setOpacity(0.0)
        self.show()
        self.raise_()
        self._sequence.start()


def show_toast(
    widget: QWidget, text: str, tone: str = "default", duration_ms: int = 2200
) -> None:
    window = widget.window()
    toast = getattr(window, "_toast", None)
    if toast is None:
        toast = Toast(window)
        window._toast = toast
    toast.popup(text, tone, duration_ms)


class AssetRow(QFrame):
    selected = Signal(str)
    terminal_requested = Signal(str)
    connect_requested = Signal(str)
    edit_requested = Signal(str)
    delete_requested = Signal(str)
    copy_requested = Signal(str)

    def __init__(self, asset: Asset, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.asset = asset
        self.setObjectName("AssetRow")
        self.setCursor(Qt.PointingHandCursor)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

        root = QHBoxLayout(self)
        root.setContentsMargins(16, 11, 12, 11)
        root.setSpacing(16)

        left = QVBoxLayout()
        left.setSpacing(5)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_row.addWidget(StatusDot(asset.status), 0, Qt.AlignVCenter)
        name = QLabel(asset.name)
        name.setObjectName("AssetName")
        name.setToolTip(asset.name)
        title_row.addWidget(name)
        title_row.addWidget(TypeBadge(asset.shell_type), 0, Qt.AlignVCenter)
        title_row.addStretch(1)

        url_row = QHBoxLayout()
        url_row.setSpacing(10)
        url = ElidedLabel()
        url.setObjectName("AssetUrl")
        url.setFont(mono_font(11))
        url.set_full_text(asset.url)
        url_row.addWidget(url, 1)

        left.addLayout(title_row)
        left.addLayout(url_row)
        os_label = QLabel(
            asset.os_info if asset.os_info else "连接后自动获取"
        )
        os_label.setObjectName("AssetOs")
        os_label.setProperty("known", bool(asset.os_info))
        os_label.setToolTip(
            asset.os_info or "成功连接 WebShell 后自动获取并保存"
        )
        left.addWidget(os_label)

        status_col = QVBoxLayout()
        status_col.setSpacing(3)
        self._pill = StatusPill(asset.status)
        self._pill.setFixedWidth(62)
        checked_at = QLabel(format_relative(asset.last_checked))
        checked_at.setObjectName("CheckedAt")
        status_col.addWidget(self._pill, 0, Qt.AlignLeft)
        status_col.addWidget(checked_at, 0, Qt.AlignLeft)

        latency = QLabel(self._latency_text())
        latency.setObjectName("Latency")
        latency.setProperty("tone", self._latency_tone())
        latency.setFixedWidth(62)
        latency.setAlignment(Qt.AlignCenter)

        actions = QHBoxLayout()
        actions.setSpacing(2)
        terminal_btn = make_button("连接", "rowConnect", 28)
        edit_btn = make_button("编辑", "rowAction", 28)
        delete_btn = make_button("删除", "rowDanger", 28)
        terminal_btn.clicked.connect(
            lambda: self.terminal_requested.emit(self.asset.id)
        )
        edit_btn.clicked.connect(lambda: self.edit_requested.emit(self.asset.id))
        delete_btn.clicked.connect(lambda: self.delete_requested.emit(self.asset.id))
        for button in (terminal_btn, edit_btn, delete_btn):
            actions.addWidget(button)

        root.addLayout(left, 1)
        root.addLayout(status_col)
        root.addWidget(latency)
        root.addLayout(actions)

    def _latency_text(self) -> str:
        if self.asset.status is AssetStatus.ONLINE and self.asset.latency_ms is not None:
            return f"{self.asset.latency_ms} ms"
        return "—"

    def _latency_tone(self) -> str:
        if self.asset.status is not AssetStatus.ONLINE or self.asset.latency_ms is None:
            return "muted"
        if self.asset.latency_ms <= 80:
            return "good"
        if self.asset.latency_ms <= 200:
            return "warn"
        return "bad"

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        repolish(self)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.selected.emit(self.asset.id)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.terminal_requested.emit(self.asset.id)
        super().mouseDoubleClickEvent(event)

    def _show_context_menu(self, position) -> None:
        menu = QMenu(self)
        connect_action = menu.addAction("验证连接")
        edit_action = menu.addAction("编辑资产")
        copy_action = menu.addAction("复制地址")
        menu.addSeparator()
        delete_action = menu.addAction("删除")

        chosen = menu.exec(self.mapToGlobal(position))
        if chosen == connect_action:
            self.connect_requested.emit(self.asset.id)
        elif chosen == edit_action:
            self.edit_requested.emit(self.asset.id)
        elif chosen == copy_action:
            self.copy_requested.emit(self.asset.id)
        elif chosen == delete_action:
            self.delete_requested.emit(self.asset.id)


class SessionTab(QFrame):
    """可关闭的会话标签：状态点 + 省略标题 + 关闭按钮。

    终端页与文件管理页共用此布局，只通过 objectName 与状态点类型区分样式。
    """

    clicked = Signal(str)
    close_requested = Signal(str)

    def __init__(
        self,
        asset: Asset,
        *,
        object_name: str,
        title_name: str,
        close_name: str,
        dot: QLabel,
        close_tooltip: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.asset_id = asset.id
        self.setObjectName(object_name)
        self.setFixedHeight(32)
        self.setCursor(Qt.PointingHandCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(9, 3, 5, 3)
        layout.setSpacing(6)

        self._dot = dot
        self._title = ElidedLabel(asset.name)
        self._title.setObjectName(title_name)
        self._title.setFixedWidth(120)
        self._title.setToolTip(asset.url)

        close_btn = make_button("×", height=20)
        close_btn.setObjectName(close_name)
        close_btn.setFixedWidth(20)
        close_btn.setToolTip(close_tooltip)
        close_btn.clicked.connect(
            lambda: self.close_requested.emit(self.asset_id)
        )

        layout.addWidget(dot)
        layout.addWidget(self._title)
        layout.addWidget(close_btn)

    def set_active(self, active: bool) -> None:
        self.setProperty("selected", active)
        self._title.setProperty("active", active)
        repolish(self)
        repolish(self._title)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.asset_id)
        super().mousePressEvent(event)


class EmptyState(QFrame):
    add_requested = Signal()

    def __init__(self, filtered: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("EmptyState")
        self.setMinimumHeight(260)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(8)
        root.addStretch(1)

        glyph = QLabel("▤")
        glyph.setObjectName("EmptyGlyph")
        glyph.setAlignment(Qt.AlignCenter)

        title = QLabel("没有匹配的资产" if filtered else "暂无资产")
        title.setObjectName("EmptyTitle")
        title.setAlignment(Qt.AlignCenter)

        hint = QLabel(
            "换个关键词试试"
            if filtered
            else "添加你的第一个 WebShell 资产，开始连接与状态监控"
        )
        hint.setObjectName("EmptyHint")
        hint.setAlignment(Qt.AlignCenter)

        root.addWidget(glyph)
        root.addWidget(title)
        root.addWidget(hint)

        if not filtered:
            root.addSpacing(6)
            add_btn = make_button("+  添加资产", "primary", 34)
            add_btn.clicked.connect(self.add_requested.emit)
            button_row = QHBoxLayout()
            button_row.addStretch(1)
            button_row.addWidget(add_btn)
            button_row.addStretch(1)
            root.addLayout(button_row)

        root.addStretch(1)


class PlaceholderView(QWidget):
    """页面默认占位视图，统一终端、文件管理与数据库页面的空状态样式。"""

    def __init__(
        self,
        glyph_text: str,
        title_text: str,
        description: str,
        action_text: str,
        note_text: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addStretch(1)

        card = QFrame()
        card.setObjectName("PlaceholderCard")
        card.setMaximumWidth(680)
        card.setMinimumWidth(500)
        inner = QVBoxLayout(card)
        inner.setContentsMargins(40, 36, 40, 32)
        inner.setSpacing(12)

        glyph = QLabel(glyph_text)
        glyph.setObjectName("PlaceholderGlyph")
        glyph.setFixedSize(64, 64)
        glyph.setAlignment(Qt.AlignCenter)
        glyph_row = QHBoxLayout()
        glyph_row.addStretch(1)
        glyph_row.addWidget(glyph)
        glyph_row.addStretch(1)

        title = QLabel(title_text)
        title.setObjectName("PlaceholderTitle")
        title.setAlignment(Qt.AlignCenter)

        desc = QLabel(description)
        desc.setObjectName("PlaceholderDesc")
        desc.setWordWrap(True)
        desc.setAlignment(Qt.AlignCenter)
        desc.setMaximumWidth(520)
        # 预留两行高度，避免说明文字行数不同导致卡片高度不一致。
        desc.setFixedHeight(desc.fontMetrics().lineSpacing() * 2)

        self.action_button = make_button(action_text, "primary", 34)
        button_row = QHBoxLayout()
        button_row.setSpacing(8)
        button_row.addStretch(1)
        button_row.addWidget(self.action_button)
        button_row.addStretch(1)

        note = QLabel(note_text)
        note.setObjectName("PlaceholderNote")
        note.setAlignment(Qt.AlignCenter)

        inner.addLayout(glyph_row)
        inner.addWidget(title)
        inner.addWidget(desc)
        inner.addSpacing(4)
        inner.addLayout(button_row)
        inner.addSpacing(4)
        inner.addWidget(note)

        layout.addWidget(card, 0, Qt.AlignHCenter)
        layout.addStretch(1)

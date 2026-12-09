"""添加 / 编辑资产对话框与确认对话框。"""

from __future__ import annotations

import json

from PySide6.QtCore import QPoint, QPointF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QPainter,
    QPalette,
    QPen,
    QStandardItem,
    QStandardItemModel,
)
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from clients.crypto import (
    CryptoStep,
    PARAMETERLESS_ALGORITHMS,
    parse_crypto_chain,
    validate_chain,
)
from domain.configs import (
    CHAIN_ALGORITHMS,
    CHAIN_ENCODINGS,
    CHAIN_ENCRYPTIONS,
    COMMUNICATION_MODES,
)
from domain.models import Asset, AssetStatus, ShellType
from repositories.asset_repository import AssetStore
from services.asset_service import normalize_url, suggest_name
from ui import theme
from ui.widgets import (
    ElidedLabel,
    StatusDot,
    TypeBadge,
    field_box,
    forward_wheel_event,
    make_button,
    pair_fields,
    repolish,
    show_error_label,
)
from services.asset_service import normalize_url, suggest_name


class _ComboItemDelegate(QStyledItemDelegate):
    """Rounded popup item highlight instead of a square selection block."""

    def sizeHint(self, option, index) -> QSize:
        hint = super().sizeHint(option, index)
        return QSize(hint.width(), 26)

    def paint(self, painter, option, index) -> None:
        selected = bool(option.state & QStyle.State_Selected)
        hovered = bool(option.state & QStyle.State_MouseOver)
        colors = theme.palette()
        if selected or hovered:
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(
                QColor(
                    colors["COMBO_SELECTED_BG"]
                    if selected
                    else colors["NAV_HOVER_BG"]
                )
            )
            painter.drawRoundedRect(option.rect.adjusted(2, 1, -2, -1), 5, 5)
            painter.restore()

        clean = QStyleOptionViewItem(option)
        clean.state &= ~(
            QStyle.State_Selected
            | QStyle.State_MouseOver
            | QStyle.State_HasFocus
        )
        clean.palette.setColor(QPalette.Text, QColor(colors["TEXT"]))
        clean.palette.setColor(
            QPalette.HighlightedText, QColor(colors["TEXT"])
        )
        super().paint(painter, clean, index)


class ComboBox(QComboBox):
    """自绘下拉箭头，避免平台样式差异。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(34)
        self.setMaxVisibleItems(10)
        self.setCursor(Qt.PointingHandCursor)
        self._item_delegate = _ComboItemDelegate(self.view())
        self.view().setItemDelegate(self._item_delegate)

    def wheelEvent(self, event) -> None:
        forward_wheel_event(self, event)

    def showPopup(self) -> None:
        popup = self.view().window()
        if popup is not self:
            if isinstance(popup, QFrame):
                popup.setFrameShape(QFrame.NoFrame)
                popup.setFrameShadow(QFrame.Plain)
            popup.setWindowFlag(Qt.NoDropShadowWindowHint, True)
            popup.setAttribute(Qt.WA_TranslucentBackground, False)
            popup.setAutoFillBackground(True)
            popup.setStyleSheet(
                "QComboBoxPrivateContainer {"
                f" background: {theme.palette()['MENU_BG']};"
                " border: none;"
                "}"
            )
        self.view().setItemDelegate(self._item_delegate)
        super().showPopup()
        self.view().setFrameShape(QFrame.NoFrame)
        self.view().setItemDelegate(self._item_delegate)

        # Keep the popup anchored below the combo instead of following the
        # currently selected row (Qt otherwise shifts it by item height).
        if popup is not self:
            view_offset = self.view().mapTo(popup, QPoint(0, 0)).y()
            combo_bottom = self.mapToGlobal(QPoint(0, self.height()))
            target_y = combo_bottom.y() - view_offset
            target_x = combo_bottom.x()
            screen = QGuiApplication.screenAt(
                self.mapToGlobal(self.rect().center())
            ) or QGuiApplication.primaryScreen()
            if screen is not None:
                available = screen.availableGeometry()
                target_x = max(
                    available.left(),
                    min(target_x, available.right() - popup.width() + 1),
                )
                if target_y + popup.height() > available.bottom() + 1:
                    target_y = max(
                        available.top(),
                        self.mapToGlobal(QPoint(0, 0)).y() - popup.height(),
                    )
            popup.move(target_x, target_y)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(theme.palette()["TEXT_DIM"]))
        pen.setWidthF(1.6)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        x = self.width() - 16
        y = self.height() / 2 - 1
        painter.drawLine(QPointF(x - 4, y - 2), QPointF(x, y + 2))
        painter.drawLine(QPointF(x, y + 2), QPointF(x + 4, y - 2))
        painter.end()


class AlgorithmComboBox(ComboBox):
    """Algorithm picker grouped into encryption and encoding sections."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        model = QStandardItemModel(self)
        for title, algorithms in (
            ("加密算法", CHAIN_ENCRYPTIONS),
            ("编码方式", CHAIN_ENCODINGS),
        ):
            header = QStandardItem(title)
            header.setEnabled(False)
            font = self.font()
            font.setBold(False)
            font.setPointSizeF(8.0)
            header.setFont(font)
            model.appendRow(header)
            for algorithm in algorithms:
                model.appendRow(QStandardItem(algorithm))
        self.setModel(model)

    def set_algorithm(self, algorithm: str) -> None:
        if algorithm not in CHAIN_ALGORITHMS:
            algorithm = CHAIN_ENCRYPTIONS[0]
        self.setCurrentIndex(self.findText(algorithm))


class BaseDialog(QDialog):
    """统一对话框外观：模态、固定宽度、深色标题栏与样式化背景。"""

    def __init__(
        self, parent: QWidget | None = None, title: str = "", width: int = 420
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setFixedWidth(width)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setAttribute(Qt.WA_StyledBackground, True)
        theme.apply_dark_title_bar(self)


class CryptoChainRow(QFrame):
    """A single client-side encryption chain step."""

    changed = Signal()
    remove_requested = Signal(object)
    move_up_requested = Signal(object)
    move_down_requested = Signal(object)

    _PARAM_LABELS = {
        "AES-CBC": "密钥 / 密码",
        "AES-256-GCM": "密钥 / 密码",
        "XOR": "密钥",
        "Base64": "字符表（可留空）",
        "Base36": "无需参数",
        "Base64URL": "无需参数",
        "Hex": "无需参数",
    }
    _PARAM_PLACEHOLDERS = {
        "AES-CBC": "留空使用连接密码",
        "AES-256-GCM": "留空使用连接密码",
        "XOR": "XOR 密钥",
        "Base64": "留空使用标准 Base64",
        "Base36": "Base36 不需要参数",
        "Base64URL": "Base64URL 不需要参数",
        "Hex": "Hex 不需要参数",
    }

    def __init__(
        self,
        algorithm: str = "AES-CBC",
        parameter: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("GeneratorStepRow")

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(6)
        self._index = QLabel("1")
        self._index.setObjectName("PaneHint")
        self._index.setFixedWidth(14)
        self._index.setAlignment(Qt.AlignCenter)

        self._algo_combo = AlgorithmComboBox()
        self._algo_combo.set_algorithm(algorithm)

        self._up_btn = make_button("↑", height=24)
        self._up_btn.setObjectName("StepIconButton")
        self._up_btn.setFixedSize(24, 24)
        self._up_btn.setToolTip("上移")
        self._down_btn = make_button("↓", height=24)
        self._down_btn.setObjectName("StepIconButton")
        self._down_btn.setFixedSize(24, 24)
        self._down_btn.setToolTip("下移")
        self._remove_btn = make_button("×", height=24)
        self._remove_btn.setObjectName("StepIconButton")
        self._remove_btn.setFixedSize(24, 24)
        self._remove_btn.setToolTip("移除步骤")

        top.addWidget(self._index)
        top.addWidget(self._algo_combo, 1)
        top.addWidget(self._up_btn)
        top.addWidget(self._down_btn)
        top.addWidget(self._remove_btn)
        root.addLayout(top)

        self._param_label = QLabel()
        self._param_label.setObjectName("FieldLabel")
        self._param_edit = QLineEdit(parameter)
        self._param_edit.setMinimumHeight(30)
        root.addWidget(self._param_label)
        root.addWidget(self._param_edit)
        self._apply_algorithm(algorithm)

        self._algo_combo.currentTextChanged.connect(self._on_algorithm_changed)
        self._param_edit.textChanged.connect(lambda _text: self.changed.emit())
        self._up_btn.clicked.connect(lambda: self.move_up_requested.emit(self))
        self._down_btn.clicked.connect(lambda: self.move_down_requested.emit(self))
        self._remove_btn.clicked.connect(lambda: self.remove_requested.emit(self))

    def _apply_algorithm(self, algorithm: str) -> None:
        self._param_label.setText(
            self._PARAM_LABELS.get(algorithm, "参数")
        )
        self._param_edit.setPlaceholderText(
            self._PARAM_PLACEHOLDERS.get(algorithm, "")
        )

    def _on_algorithm_changed(self, algorithm: str) -> None:
        self._param_edit.blockSignals(True)
        self._param_edit.clear()
        self._param_edit.blockSignals(False)
        self._apply_algorithm(algorithm)
        self.changed.emit()

    def algorithm(self) -> str:
        return self._algo_combo.currentText()

    def parameter(self) -> str:
        return self._param_edit.text().strip()

    def set_index(self, index: int) -> None:
        self._index.setText(str(index))

    def set_move_enabled(self, can_up: bool, can_down: bool) -> None:
        self._up_btn.setEnabled(can_up)
        self._down_btn.setEnabled(can_down)


class CryptoChainDialog(BaseDialog):
    """Configure the ordered request-encryption chain for an asset."""

    def __init__(
        self,
        parent: QWidget | None = None,
        chain: list[dict] | None = None,
    ) -> None:
        super().__init__(parent, "配置加密链", 600)
        self.values: list[dict] | None = None
        self._rows: list[CryptoChainRow] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 22)
        root.setSpacing(12)

        title = QLabel("配置加密链")
        title.setObjectName("DialogTitle")
        subtitle = QLabel("按顺序配置客户端请求加密与编码步骤")
        subtitle.setObjectName("DialogSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)

        chain_label = QLabel("加密链")
        chain_label.setObjectName("GeneratorSectionLabel")
        root.addWidget(chain_label)
        self._rows_layout = QVBoxLayout()
        self._rows_layout.setSpacing(8)
        root.addLayout(self._rows_layout)

        add_row = QHBoxLayout()
        hint = QLabel("最后一步必须选择一种编码方式")
        hint.setObjectName("PaneHint")
        hint.setWordWrap(False)
        hint.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        add_row.addWidget(hint)
        add_row.addStretch(1)
        add_btn = make_button("+  添加步骤", "ghost", 30)
        add_btn.clicked.connect(lambda: self._add_row())
        add_row.addWidget(add_btn)
        root.addLayout(add_row)

        self.error_label = QLabel()
        self.error_label.setObjectName("ErrorLabel")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        root.addWidget(self.error_label)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        cancel_btn = make_button("取消", "ghost", 34)
        cancel_btn.setAutoDefault(False)
        cancel_btn.clicked.connect(self.reject)
        save_btn = make_button("保存", "primary", 34)
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._save)
        footer.addWidget(cancel_btn)
        footer.addStretch(1)
        footer.addWidget(save_btn)
        root.addLayout(footer)

        for step in chain or []:
            if isinstance(step, dict):
                self._add_row(
                    str(step.get("algorithm", "AES-CBC")),
                    str(step.get("parameter", "")),
                )
        self.adjustSize()

    def _add_row(
        self, algorithm: str = "AES-CBC", parameter: str = ""
    ) -> None:
        row = CryptoChainRow(algorithm, parameter)
        row.remove_requested.connect(self._remove_row)
        row.move_up_requested.connect(
            lambda item: self._move_row(item, -1)
        )
        row.move_down_requested.connect(
            lambda item: self._move_row(item, 1)
        )
        self._rows.append(row)
        self._rows_layout.addWidget(row)
        self._update_rows()
        self.adjustSize()

    def _remove_row(self, row: CryptoChainRow) -> None:
        if row not in self._rows:
            return
        self._rows.remove(row)
        self._rows_layout.removeWidget(row)
        row.setParent(None)
        row.deleteLater()
        self._update_rows()
        self.adjustSize()

    def _move_row(self, row: CryptoChainRow, delta: int) -> None:
        try:
            index = self._rows.index(row)
        except ValueError:
            return
        target = index + delta
        if not 0 <= target < len(self._rows):
            return
        self._rows[index], self._rows[target] = (
            self._rows[target],
            self._rows[index],
        )
        for item in self._rows:
            self._rows_layout.removeWidget(item)
        for position, item in enumerate(self._rows):
            self._rows_layout.insertWidget(position, item)
        self._update_rows()
        self.adjustSize()

    def _update_rows(self) -> None:
        total = len(self._rows)
        for index, row in enumerate(self._rows):
            row.set_index(index + 1)
            row.set_move_enabled(index > 0, index < total - 1)

    def _show_error(self, message: str) -> None:
        show_error_label(self.error_label, message)
        self.adjustSize()

    def _save(self) -> None:
        chain = [
            CryptoStep(
                row.algorithm(),
                "" if row.algorithm() in PARAMETERLESS_ALGORITHMS
                else row.parameter(),
            )
            for row in self._rows
        ]
        try:
            validate_chain(chain)
        except ValueError as exc:
            self._show_error(str(exc))
            return
        self.values = [
            {"algorithm": step.algorithm, "parameter": step.parameter}
            for step in chain
        ]
        self.accept()


class AssetDialog(BaseDialog):
    def __init__(self, parent: QWidget | None = None, asset: Asset | None = None) -> None:
        super().__init__(parent, "编辑资产" if asset else "添加资产", 560)
        self.mode = "cancel"
        self.values: dict = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 22)
        root.setSpacing(14)

        title = QLabel("编辑资产" if asset else "添加资产")
        title.setObjectName("DialogTitle")
        subtitle = QLabel("配置 WebShell 地址与连接参数")
        subtitle.setObjectName("DialogSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)
        root.addSpacing(2)

        self.name_edit = QLineEdit(placeholderText="留空将根据地址自动生成")
        self.url_edit = QLineEdit(placeholderText="http://example.com/uploads/shell.php")
        self.secret_edit = QLineEdit(placeholderText="如 metadata")
        self.remark_edit = QLineEdit(placeholderText="备注（可选）")
        for editor in (self.name_edit, self.url_edit, self.secret_edit, self.remark_edit):
            editor.setMinimumHeight(34)

        self.type_combo = ComboBox()
        self.type_combo.addItems(["PHP", "JSP"])
        self.method_combo = ComboBox()
        self.method_combo.addItems(list(COMMUNICATION_MODES))

        self._chain: list[dict] = []
        self.chain_summary = QLineEdit()
        self.chain_summary.setReadOnly(True)
        self.chain_summary.setPlaceholderText("无加密")
        self.chain_summary.setMinimumHeight(34)
        chain_box = QWidget()
        chain_row = QHBoxLayout(chain_box)
        chain_row.setContentsMargins(0, 0, 0, 0)
        chain_row.setSpacing(8)
        chain_row.addWidget(self.chain_summary, 1)
        chain_btn = make_button("配置", "ghost", 34)
        chain_btn.clicked.connect(self._open_chain)
        chain_row.addWidget(chain_btn)

        root.addWidget(field_box("资产名称", self.name_edit))
        root.addWidget(field_box("WebShell 地址 *", self.url_edit))
        pair_fields(
            root,
            "脚本类型",
            self.type_combo,
            "通信方式",
            self.method_combo,
        )
        root.addWidget(field_box("连接密码", self.secret_edit))
        root.addWidget(field_box("加密链", chain_box))
        root.addWidget(field_box("备注", self.remark_edit))

        self.error_label = QLabel()
        self.error_label.setObjectName("ErrorLabel")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        root.addWidget(self.error_label)
        self.url_edit.textChanged.connect(self._clear_error)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        cancel_btn = make_button("取消", "ghost", 34)
        cancel_btn.setAutoDefault(False)
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)
        footer.addStretch(1)

        buttons = (
            (("仅保存", None, "save", False), ("添加并连接", "primary", "connect", True))
            if asset is None
            else (("保存修改", "primary", "update", True),)
        )
        for text, variant, mode, default in buttons:
            button = make_button(text, variant, 34)
            button.setAutoDefault(default)
            button.setDefault(default)
            button.clicked.connect(lambda _=False, m=mode: self._submit(m))
            footer.addWidget(button)
        root.addLayout(footer)

        if asset is not None:
            self._fill_from_asset(asset)
        self.url_edit.setFocus()

    def _fill_from_asset(self, asset: Asset) -> None:
        self.name_edit.setText(asset.name)
        self.url_edit.setText(asset.url)
        self.type_combo.setCurrentIndex(
            self.type_combo.findText(asset.shell_type.value)
        )
        method_index = self.method_combo.findText(asset.method)
        if method_index >= 0:
            self.method_combo.setCurrentIndex(method_index)
        self.secret_edit.setText(asset.secret)
        try:
            chain = parse_crypto_chain(asset.crypto_chain)
        except ValueError:
            chain = []
        self._chain = [
            {"algorithm": step.algorithm, "parameter": step.parameter}
            for step in chain
        ]
        self._update_chain_summary()
        self.remark_edit.setText(asset.remark)

    def _open_chain(self) -> None:
        dialog = CryptoChainDialog(self, self._chain)
        if dialog.exec() == QDialog.Accepted and dialog.values is not None:
            self._chain = dialog.values
            self._update_chain_summary()

    def _update_chain_summary(self) -> None:
        names = [
            str(step.get("algorithm", "")).strip()
            for step in self._chain
        ]
        summary = " → ".join(name for name in names if name)
        self.chain_summary.setText(summary or "无加密")

    def _submit(self, mode: str) -> None:
        url = normalize_url(self.url_edit.text())
        if url is None:
            self._show_error("请输入有效的 WebShell 地址（需为 http/https）")
            return
        secret = self.secret_edit.text().strip()
        if not secret:
            self._show_error("请输入连接密码")
            return
        steps = [
            CryptoStep(
                str(step.get("algorithm", "")).strip(),
                ""
                if str(step.get("algorithm", "")).strip()
                in PARAMETERLESS_ALGORITHMS
                else str(step.get("parameter", "")).strip(),
            )
            for step in self._chain
        ]
        try:
            validate_chain(steps, secret)
        except ValueError as exc:
            self._show_error(str(exc))
            return
        chain = [
            {"algorithm": step.algorithm, "parameter": step.parameter}
            for step in steps
        ]

        self._clear_error()
        self.url_edit.setText(url)
        self.values = {
            "name": self.name_edit.text().strip() or suggest_name(url),
            "url": url,
            "shell_type": ShellType(self.type_combo.currentText()),
            "method": self.method_combo.currentText(),
            "secret": secret,
            "cipher": "自定义" if chain else "默认",
            "crypto_chain": json.dumps(chain, ensure_ascii=False),
            "remark": self.remark_edit.text().strip(),
        }
        self.mode = mode
        self.accept()

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.show()
        self.url_edit.setProperty("invalid", True)
        repolish(self.url_edit)
        self.url_edit.setFocus()
        self.adjustSize()

    def _clear_error(self) -> None:
        if not self.error_label.isVisible():
            return
        self.error_label.hide()
        self.url_edit.setProperty("invalid", False)
        repolish(self.url_edit)
        self.adjustSize()


class _PickerRow(QFrame):
    """在线资产选择行，点击即连接。"""

    chosen = Signal(str)

    def __init__(self, asset: Asset, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.asset = asset
        self.setObjectName("PickerRow")
        self.setCursor(Qt.PointingHandCursor)

        row = QHBoxLayout(self)
        row.setContentsMargins(14, 9, 12, 9)
        row.setSpacing(10)
        row.addWidget(StatusDot(AssetStatus.ONLINE), 0, Qt.AlignVCenter)

        details = QVBoxLayout()
        details.setSpacing(3)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        name = QLabel(asset.name)
        name.setObjectName("PickerName")
        name.setMaximumWidth(320)
        title_row.addWidget(name)
        title_row.addWidget(TypeBadge(asset.shell_type), 0, Qt.AlignVCenter)
        title_row.addStretch(1)

        url = ElidedLabel()
        url.setObjectName("PickerUrl")
        url.setFont(theme.mono_font(11))
        url.setMinimumWidth(240)
        url.set_full_text(asset.url)

        details.addLayout(title_row)
        details.addWidget(url)
        row.addLayout(details, 1)

        arrow = QLabel("→")
        arrow.setObjectName("PickerArrow")
        row.addWidget(arrow, 0, Qt.AlignVCenter)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.chosen.emit(self.asset.id)
        super().mousePressEvent(event)


class OnlineAssetDialog(BaseDialog):
    """选择在线资产并直接建立终端会话。"""

    def __init__(
        self, parent: QWidget | None = None, store: AssetStore | None = None
    ) -> None:
        super().__init__(parent, "选择在线资产", 560)
        self._store = store
        self._selected: Asset | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 20)
        root.setSpacing(12)

        title = QLabel("选择在线资产")
        title.setObjectName("DialogTitle")
        subtitle = QLabel("仅显示状态为「在线」的资产，选择后将自动建立终端会话。")
        subtitle.setObjectName("DialogSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        online = [
            asset
            for asset in (store.all() if store is not None else [])
            if asset.status is AssetStatus.ONLINE
        ]
        if online:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setMaximumHeight(320)

            container = QWidget()
            rows = QVBoxLayout(container)
            rows.setContentsMargins(0, 2, 4, 2)
            rows.setSpacing(6)
            for asset in online:
                row = _PickerRow(asset)
                row.chosen.connect(self._choose)
                rows.addWidget(row)
                row.show()
            rows.addStretch(1)
            scroll.setWidget(container)
            root.addWidget(scroll, 1)
        else:
            empty = QVBoxLayout()
            empty.setSpacing(6)
            glyph = QLabel("●")
            glyph.setObjectName("PickerEmptyGlyph")
            glyph.setAlignment(Qt.AlignCenter)
            empty_title = QLabel("暂无在线资产")
            empty_title.setObjectName("PickerEmptyTitle")
            empty_title.setAlignment(Qt.AlignCenter)
            empty_hint = QLabel("请先在资源管理中刷新资产状态后再试。")
            empty_hint.setObjectName("PickerEmptyHint")
            empty_hint.setWordWrap(True)
            empty_hint.setAlignment(Qt.AlignCenter)
            empty.addSpacing(14)
            empty.addWidget(glyph)
            empty.addWidget(empty_title)
            empty.addWidget(empty_hint)
            empty.addSpacing(10)
            root.addLayout(empty)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        if online:
            count = QLabel(f"{len(online)} 个在线资产")
            count.setObjectName("PickerCount")
            footer.addWidget(count)
        footer.addStretch(1)
        cancel_btn = make_button("取消" if online else "关闭", "ghost", 32)
        cancel_btn.setDefault(True)
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)
        root.addLayout(footer)

    def _choose(self, asset_id: str) -> None:
        if self._store is None:
            return
        asset = self._store.get(asset_id)
        if asset is None or asset.status is not AssetStatus.ONLINE:
            return
        self._selected = asset
        self.accept()

    def selected_asset(self) -> Asset | None:
        return self._selected


def choose_online_asset(
    parent: QWidget, store: AssetStore
) -> Asset | None:
    """Show the online asset picker and return the chosen asset."""
    dialog = OnlineAssetDialog(parent, store)
    if dialog.exec() != QDialog.Accepted:
        return None
    return dialog.selected_asset()


class ConfirmDialog(BaseDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        title: str = "确认操作",
        message: str = "",
        confirm_text: str = "确定",
        danger: bool = True,
    ) -> None:
        super().__init__(parent, title, 420)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(10)

        title_label = QLabel(title)
        title_label.setObjectName("DialogTitle")
        message_label = QLabel(message)
        message_label.setObjectName("DialogMessage")
        message_label.setWordWrap(True)
        root.addWidget(title_label)
        root.addWidget(message_label)
        root.addSpacing(8)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer.addStretch(1)
        cancel_btn = make_button("取消", "ghost", 32)
        cancel_btn.setDefault(True)
        cancel_btn.clicked.connect(self.reject)
        confirm_btn = make_button(
            confirm_text, "dangerSolid" if danger else "primary", 32
        )
        confirm_btn.clicked.connect(self.accept)
        footer.addWidget(cancel_btn)
        footer.addWidget(confirm_btn)
        root.addLayout(footer)


class ErrorDialog(BaseDialog):
    """Styled error alert used for operation failures."""

    def __init__(
        self,
        parent: QWidget | None = None,
        title: str = "操作失败",
        message: str = "",
    ) -> None:
        super().__init__(parent, title, 500)
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 24, 26, 20)
        root.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(12)
        glyph = QLabel("!")
        glyph.setObjectName("DialogErrorGlyph")
        glyph.setFixedSize(38, 38)
        glyph.setAlignment(Qt.AlignCenter)
        title_label = QLabel(title)
        title_label.setObjectName("DialogTitle")
        header.addWidget(glyph, 0, Qt.AlignTop)
        header.addWidget(title_label, 1)
        root.addLayout(header)

        message_label = QLabel(message)
        message_label.setObjectName("DialogMessage")
        message_label.setWordWrap(True)
        message_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        root.addWidget(message_label)
        root.addSpacing(4)

        footer = QHBoxLayout()
        footer.addStretch(1)
        ok_btn = make_button("知道了", "primary", 32)
        ok_btn.setDefault(True)
        ok_btn.clicked.connect(self.accept)
        footer.addWidget(ok_btn)
        root.addLayout(footer)


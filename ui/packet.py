"""Standalone request-header and request-behavior customization page."""

from __future__ import annotations

import json
from urllib.parse import quote_plus

from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from domain.configs import PARAMETER_NAME
from runtime.packet_runtime import (
    ATTACHMENT_ID_PARAMETER,
    MANAGED_HEADER_NAMES,
)
from ui import theme
from ui.dialogs import ComboBox
from ui.widgets import (
    CheckBox,
    field_box,
    make_button,
    pair_fields,
    show_toast,
    titled_card,
)
from services.packet_service import PacketSettings, PacketSettingsService

_CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)
_HEADER_PRESETS = {
    "默认": {
        "Accept": "*/*",
        "User-Agent": "Mozilla/5.0",
        "Content-Type": "application/x-www-form-urlencoded",
    },
    "浏览器": {
        "Accept": (
            "text/html,application/xhtml+xml,application/xml;q=0.9,"
            "image/avif,image/webp,*/*;q=0.8"
        ),
        "User-Agent": _CHROME_UA,
        "Content-Type": "application/x-www-form-urlencoded",
    },
    "JSON API": {
        "Accept": "application/json, text/plain, */*",
        "User-Agent": _CHROME_UA,
        "Content-Type": "application/json",
    },
}
_DEFAULT_HEADER_PRESET = "浏览器"
_RANDOM_PLACEHOLDER = "<随机32位>"


class KeyValueRow(QWidget):
    """One editable name/value pair used by headers, query and body parameters."""

    changed = Signal()
    remove_requested = Signal(object)

    def __init__(
        self,
        name: str = "",
        value: str = "",
        *,
        name_placeholder: str = "名称",
        value_placeholder: str = "值",
        name_tooltip: str = "",
        remove_tooltip: str = "移除",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.name_edit = QLineEdit(name, placeholderText=name_placeholder)
        if name_tooltip:
            self.name_edit.setToolTip(name_tooltip)
        self.value_edit = QLineEdit(value, placeholderText=value_placeholder)
        self.name_edit.setMinimumHeight(30)
        self.value_edit.setMinimumHeight(30)

        remove_btn = make_button("×", height=24)
        remove_btn.setObjectName("StepIconButton")
        remove_btn.setFixedSize(24, 24)
        remove_btn.setToolTip(remove_tooltip)
        remove_btn.clicked.connect(
            lambda: self.remove_requested.emit(self)
        )

        layout.addWidget(self.name_edit, 2)
        layout.addWidget(self.value_edit, 3)
        layout.addWidget(remove_btn)

        self.name_edit.textChanged.connect(
            lambda _text: self.changed.emit()
        )
        self.value_edit.textChanged.connect(
            lambda _text: self.changed.emit()
        )

    def values(self) -> tuple[str, str]:
        return (
            self.name_edit.text().strip(),
            self.value_edit.text().strip(),
        )


class PacketPage(QWidget):
    """Request-header presets plus request-behavior configuration."""

    def __init__(
        self,
        parent: QWidget | None = None,
        packet_service: PacketSettingsService | None = None,
    ) -> None:
        super().__init__(parent)
        self._applying_preset = False
        self._preview_updating = False
        self._loading = True
        self._packet_service = packet_service or PacketSettingsService()
        self._custom_header_rows: list[KeyValueRow] = []
        self._query_parameter_rows: list[KeyValueRow] = []
        self._body_parameter_rows: list[KeyValueRow] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)
        root.addLayout(self._build_header())

        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(10)
        splitter.addWidget(self._build_config_panel())
        splitter.addWidget(self._build_preview_panel())
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([500, 500])
        root.addWidget(splitter, 1)

        self._connect_signals()
        saved = self._packet_service.load()
        if saved is None:
            self._load_defaults()
        else:
            self._apply_packet_settings(saved)
        self._loading = False
        self._persist_packet()

    # ---------- header ----------
    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(3)
        title = QLabel("数据包自定义")
        title.setObjectName("PageTitle")
        subtitle = QLabel("请求头配置 · 请求参数配置 · 频率与心跳")
        subtitle.setObjectName("PageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles)
        header.addStretch(1)

        reset_btn = make_button("恢复默认", "ghost", 34)
        reset_btn.clicked.connect(self._reset)
        header.addWidget(reset_btn)

        save_btn = make_button("保存配置", "primary", 34)
        save_btn.setToolTip(
            "请求头、GET 参数和请求体参数会自动应用到所有 WebShell 连接"
        )
        save_btn.clicked.connect(self._save_config)
        header.addWidget(save_btn)
        return header

    # ---------- left configuration ----------
    def _build_config_panel(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(410)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(12)
        layout.addWidget(self._build_headers_card())
        layout.addWidget(self._build_traffic_card())
        layout.addWidget(self._build_frequency_card())
        layout.addStretch(1)
        scroll.setWidget(container)
        return scroll

    def _build_headers_card(self) -> QFrame:
        card, layout = titled_card("请求头配置")

        header_row = QHBoxLayout()
        header_row.setSpacing(8)
        preset_label = QLabel("请求头预设")
        preset_label.setObjectName("FieldLabel")
        self._header_preset_combo = ComboBox()
        self._header_preset_combo.addItems([*_HEADER_PRESETS, "自定义"])
        header_row.addWidget(preset_label)
        header_row.addWidget(self._header_preset_combo, 1)
        layout.addLayout(header_row)

        self._accept_edit = QLineEdit(placeholderText="*/*")
        layout.addWidget(field_box("Accept", self._accept_edit))
        self._content_type_edit = QLineEdit(
            placeholderText="application/x-www-form-urlencoded"
        )
        layout.addWidget(
            field_box("Content-Type", self._content_type_edit)
        )

        self._user_agent_edit = QLineEdit(
            placeholderText="Mozilla/5.0 ..."
        )
        layout.addWidget(
            field_box("User-Agent", self._user_agent_edit)
        )

        custom_header = QHBoxLayout()
        custom_header.setSpacing(8)
        custom_label = QLabel("自定义请求头")
        custom_label.setObjectName("GeneratorSectionLabel")
        custom_header.addWidget(custom_label)
        custom_header.addStretch(1)
        add_btn = make_button("+  添加", "ghost", 26)
        add_btn.setToolTip(
            "添加额外请求头；Host、Accept、User-Agent、Content-Type、"
            "Content-Length、Connection 由上方配置自动生成"
        )
        add_btn.clicked.connect(self._add_custom_header)
        custom_header.addWidget(add_btn)
        layout.addLayout(custom_header)

        self._custom_headers_layout = QVBoxLayout()
        self._custom_headers_layout.setContentsMargins(0, 0, 0, 0)
        self._custom_headers_layout.setSpacing(8)
        layout.addLayout(self._custom_headers_layout)
        return card

    def _build_traffic_card(self) -> QFrame:
        card, layout = titled_card("请求参数配置")

        query_header = QHBoxLayout()
        query_header.setSpacing(8)
        query_label = QLabel("GET 参数")
        query_label.setObjectName("GeneratorSectionLabel")
        query_header.addWidget(query_label)
        query_header.addStretch(1)
        add_query_btn = make_button("+  添加", "ghost", 26)
        add_query_btn.setToolTip(
            "添加 URL 查询参数；参数会追加到所有 WebShell 请求的 URL"
        )
        add_query_btn.clicked.connect(self._add_query_parameter)
        query_header.addWidget(add_query_btn)
        layout.addLayout(query_header)

        self._query_parameters_layout = QVBoxLayout()
        self._query_parameters_layout.setContentsMargins(0, 0, 0, 0)
        self._query_parameters_layout.setSpacing(8)
        layout.addLayout(self._query_parameters_layout)

        parameter_header = QHBoxLayout()
        parameter_header.setSpacing(8)
        parameter_label = QLabel("请求体参数")
        parameter_label.setObjectName("GeneratorSectionLabel")
        parameter_header.addWidget(parameter_label)
        parameter_header.addStretch(1)
        add_btn = make_button("+  添加", "ghost", 26)
        add_btn.setToolTip(
            "添加请求体参数；参数会追加到示例请求体"
        )
        add_btn.clicked.connect(self._add_body_parameter)
        parameter_header.addWidget(add_btn)
        layout.addLayout(parameter_header)

        self._body_parameters_layout = QVBoxLayout()
        self._body_parameters_layout.setContentsMargins(0, 0, 0, 0)
        self._body_parameters_layout.setSpacing(8)
        layout.addLayout(self._body_parameters_layout)

        hint = QLabel(
            "参数值留空时，每次请求自动填充 32 位十六进制字符"
            "（0-9、a-f）"
        )
        hint.setObjectName("PaneHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        return card

    def _build_frequency_card(self) -> QFrame:
        card, layout = titled_card("频率与心跳")

        self._delay_min_edit = self._int_edit("0")
        self._delay_max_edit = self._int_edit("0")
        pair_fields(
            layout,
            "最小请求间隔（ms）",
            self._delay_min_edit,
            "最大请求间隔（ms）",
            self._delay_max_edit,
            spacing=10,
        )

        self._heartbeat_cb = CheckBox("启用心跳包")
        self._heartbeat_cb.setToolTip(
            "按随机间隔发送轻量请求，维持会话并模拟正常活跃度"
        )
        layout.addWidget(self._heartbeat_cb)
        self._heartbeat_min_edit = self._int_edit("60")
        self._heartbeat_max_edit = self._int_edit("120")
        pair_fields(
            layout,
            "心跳间隔最小（秒）",
            self._heartbeat_min_edit,
            "最大（秒）",
            self._heartbeat_max_edit,
            spacing=10,
        )

        hint = QLabel(
            "请求间隔为随机区间，0 表示不限制；"
            "启用心跳后按设定的随机间隔在后台发送"
        )
        hint.setObjectName("PaneHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        return card

    # ---------- right preview ----------
    def _build_preview_panel(self) -> QWidget:
        card = QFrame()
        card.setObjectName("GeneratorPreviewCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel("示例请求包")
        title.setObjectName("GeneratorPreviewTitle")
        header.addWidget(title)
        header.addStretch(1)
        self._status_label = QLabel("等待配置")
        self._status_label.setObjectName("StatusChip")
        header.addWidget(self._status_label)
        layout.addLayout(header)

        summary = QHBoxLayout()
        summary.setSpacing(6)
        self._summary_target = QLabel("POST · 示例请求")
        self._summary_target.setObjectName("Chip")
        summary.addWidget(self._summary_target)
        summary.addStretch(1)
        layout.addLayout(summary)

        self._preview = QPlainTextEdit()
        self._preview.setObjectName("GeneratorRequestPreview")
        self._preview.setFont(theme.mono_font(11))
        self._preview.setToolTip(
            "根据当前配置生成的完整示例请求，可直接编辑；"
            "修改配置后会重新生成"
        )
        layout.addWidget(self._preview, 1)
        return card

    # ---------- helpers ----------
    @staticmethod
    def _int_edit(default: str) -> QLineEdit:
        editor = QLineEdit(default)
        editor.setValidator(QIntValidator(0, 3_600_000, editor))
        return editor

    # ---------- UI state ----------
    def _connect_signals(self) -> None:
        for editor in (
            self._accept_edit,
            self._user_agent_edit,
            self._content_type_edit,
        ):
            editor.textChanged.connect(self._on_header_field_edited)
        self._header_preset_combo.currentTextChanged.connect(
            self._on_header_preset_changed
        )
        self._preview.textChanged.connect(self._on_preview_edited)
        for editor in (
            self._delay_min_edit,
            self._delay_max_edit,
            self._heartbeat_min_edit,
            self._heartbeat_max_edit,
        ):
            editor.textChanged.connect(self._on_packet_value_changed)
        self._heartbeat_cb.toggled.connect(
            self._on_packet_value_changed
        )
        self._heartbeat_cb.toggled.connect(self._on_heartbeat_toggled)

    def _on_heartbeat_toggled(self, checked: bool) -> None:
        self._heartbeat_min_edit.setEnabled(checked)
        self._heartbeat_max_edit.setEnabled(checked)

    def _load_defaults(self) -> None:
        self._clear_custom_headers()
        self._clear_query_parameters()
        self._clear_body_parameters()
        self._header_preset_combo.setCurrentText(_DEFAULT_HEADER_PRESET)
        self._apply_header_preset(_DEFAULT_HEADER_PRESET)
        self._delay_min_edit.setText("0")
        self._delay_max_edit.setText("0")
        self._heartbeat_cb.setChecked(False)
        self._heartbeat_min_edit.setText("60")
        self._heartbeat_max_edit.setText("120")
        self._on_heartbeat_toggled(False)
        self._status_label.setText("等待配置")
        self._refresh_preview()

    def _apply_header_preset(self, name: str) -> None:
        preset = _HEADER_PRESETS.get(name)
        if preset is None:
            return
        self._applying_preset = True
        self._accept_edit.setText(preset["Accept"])
        self._user_agent_edit.setText(preset["User-Agent"])
        self._content_type_edit.setText(preset["Content-Type"])
        self._applying_preset = False
        self._refresh_preview()
        self._persist_packet()

    def _on_header_preset_changed(self, text: str) -> None:
        if text in _HEADER_PRESETS:
            self._apply_header_preset(text)

    def _new_custom_header_row(
        self, name: str = "", value: str = ""
    ) -> KeyValueRow:
        row = KeyValueRow(
            name,
            value,
            name_placeholder="Header 名称",
            value_placeholder="值（可为空）",
            name_tooltip=(
                "Host、Accept、User-Agent、Content-Type、Content-Length、"
                "Connection 由上方配置生成，无需重复添加"
            ),
            remove_tooltip="移除请求头",
        )
        row.changed.connect(self._on_packet_value_changed)
        row.remove_requested.connect(self._remove_custom_header)
        self._custom_header_rows.append(row)
        self._custom_headers_layout.addWidget(row)
        return row

    def _add_custom_header(self) -> None:
        row = self._new_custom_header_row()
        row.name_edit.setFocus()
        self._refresh_preview()
        self._persist_packet()

    def _remove_custom_header(self, row: KeyValueRow) -> None:
        if row not in self._custom_header_rows:
            return
        self._custom_header_rows.remove(row)
        self._custom_headers_layout.removeWidget(row)
        row.setParent(None)
        row.deleteLater()
        self._refresh_preview()
        self._persist_packet()

    def _clear_custom_headers(self) -> None:
        for row in self._custom_header_rows:
            self._custom_headers_layout.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
        self._custom_header_rows.clear()

    def _new_body_parameter_row(
        self, name: str = "", value: str = ""
    ) -> KeyValueRow:
        row = KeyValueRow(
            name,
            value,
            name_placeholder="参数名",
            value_placeholder="参数值",
            name_tooltip=(
                f"不要使用 {PARAMETER_NAME}；示例请求中的主 Payload "
                f"参数为 {PARAMETER_NAME}=payload"
            ),
            remove_tooltip="移除参数",
        )
        row.changed.connect(self._on_packet_value_changed)
        row.remove_requested.connect(self._remove_body_parameter)
        self._body_parameter_rows.append(row)
        self._body_parameters_layout.addWidget(row)
        return row

    def _add_body_parameter(self) -> None:
        row = self._new_body_parameter_row()
        row.name_edit.setFocus()
        self._refresh_preview()
        self._persist_packet()

    def _remove_body_parameter(self, row: KeyValueRow) -> None:
        if row not in self._body_parameter_rows:
            return
        self._body_parameter_rows.remove(row)
        self._body_parameters_layout.removeWidget(row)
        row.setParent(None)
        row.deleteLater()
        self._refresh_preview()
        self._persist_packet()

    def _clear_body_parameters(self) -> None:
        for row in self._body_parameter_rows:
            self._body_parameters_layout.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
        self._body_parameter_rows.clear()

    def _new_query_parameter_row(
        self, name: str = "", value: str = ""
    ) -> KeyValueRow:
        row = KeyValueRow(
            name,
            value,
            name_placeholder="参数名",
            value_placeholder="参数值（可为空）",
            name_tooltip=(
                f"不要使用 {PARAMETER_NAME}；GET 模式下主 Payload "
                f"参数为 {PARAMETER_NAME}=payload"
            ),
            remove_tooltip="移除 GET 参数",
        )
        row.changed.connect(self._on_packet_value_changed)
        row.remove_requested.connect(self._remove_query_parameter)
        self._query_parameter_rows.append(row)
        self._query_parameters_layout.addWidget(row)
        return row

    def _add_query_parameter(self) -> None:
        row = self._new_query_parameter_row()
        row.name_edit.setFocus()
        self._refresh_preview()
        self._persist_packet()

    def _remove_query_parameter(self, row: KeyValueRow) -> None:
        if row not in self._query_parameter_rows:
            return
        self._query_parameter_rows.remove(row)
        self._query_parameters_layout.removeWidget(row)
        row.setParent(None)
        row.deleteLater()
        self._refresh_preview()
        self._persist_packet()

    def _clear_query_parameters(self) -> None:
        for row in self._query_parameter_rows:
            self._query_parameters_layout.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
        self._query_parameter_rows.clear()

    def _query_parameters(self) -> list[tuple[str, str]]:
        parameters: list[tuple[str, str]] = []
        for row in self._query_parameter_rows:
            name, value = row.values()
            if name and name.casefold() != PARAMETER_NAME.casefold():
                parameters.append((name, value))
        return parameters

    def _body_parameters(self) -> list[tuple[str, str]]:
        parameters: list[tuple[str, str]] = []
        for row in self._body_parameter_rows:
            name, value = row.values()
            if name and name.casefold() != PARAMETER_NAME.casefold():
                parameters.append((name, value))
        return parameters

    def _on_packet_value_changed(self, *_args) -> None:
        self._refresh_preview()
        self._persist_packet()

    def _on_header_field_edited(self) -> None:
        if self._applying_preset:
            return
        if self._header_preset_combo.currentText() != "自定义":
            self._header_preset_combo.blockSignals(True)
            self._header_preset_combo.setCurrentText("自定义")
            self._header_preset_combo.blockSignals(False)
        self._refresh_preview()
        self._persist_packet()

    def _packet_settings(self) -> PacketSettings:
        custom_headers: list[tuple[str, str]] = []
        for row in self._custom_header_rows:
            name, value = row.values()
            if name:
                custom_headers.append((name, value))
        query_params: list[tuple[str, str]] = []
        for row in self._query_parameter_rows:
            name, value = row.values()
            if name:
                query_params.append((name, value))
        body_params: list[tuple[str, str]] = []
        for row in self._body_parameter_rows:
            name, value = row.values()
            if name:
                body_params.append((name, value))
        return PacketSettings(
            preset=self._header_preset_combo.currentText(),
            accept=self._accept_edit.text().strip(),
            user_agent=self._user_agent_edit.text().strip(),
            content_type=self._content_type_edit.text().strip(),
            custom_headers=custom_headers,
            query_params=query_params,
            body_params=body_params,
            delay_min_ms=self._delay_min_edit.text(),
            delay_max_ms=self._delay_max_edit.text(),
            heartbeat_enabled=self._heartbeat_cb.isChecked(),
            heartbeat_min_seconds=self._heartbeat_min_edit.text(),
            heartbeat_max_seconds=self._heartbeat_max_edit.text(),
        )

    def _persist_packet(self) -> None:
        if self._loading:
            return
        self._packet_service.save(self._packet_settings())

    def _apply_packet_settings(self, settings: PacketSettings) -> None:
        self._clear_custom_headers()
        self._clear_query_parameters()
        self._clear_body_parameters()
        for editor, text in (
            (self._accept_edit, settings.accept),
            (self._user_agent_edit, settings.user_agent),
            (self._content_type_edit, settings.content_type),
        ):
            editor.blockSignals(True)
            editor.setText(text)
            editor.blockSignals(False)
        self._header_preset_combo.blockSignals(True)
        index = self._header_preset_combo.findText(settings.preset)
        if index < 0:
            index = self._header_preset_combo.findText("自定义")
        self._header_preset_combo.setCurrentIndex(index)
        self._header_preset_combo.blockSignals(False)

        for editor, text in (
            (self._delay_min_edit, settings.delay_min_ms),
            (self._delay_max_edit, settings.delay_max_ms),
            (self._heartbeat_min_edit, settings.heartbeat_min_seconds),
            (self._heartbeat_max_edit, settings.heartbeat_max_seconds),
        ):
            editor.blockSignals(True)
            editor.setText(text)
            editor.blockSignals(False)
        checkbox = self._heartbeat_cb
        checkbox.blockSignals(True)
        checkbox.setChecked(settings.heartbeat_enabled)
        checkbox.blockSignals(False)
        self._on_heartbeat_toggled(self._heartbeat_cb.isChecked())

        for name, value in settings.custom_headers:
            self._new_custom_header_row(name, value)
        for name, value in settings.query_params:
            self._new_query_parameter_row(name, value)
        for name, value in settings.body_params:
            self._new_body_parameter_row(name, value)
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        self._set_preview_text(self._request_preview_text())
        self._status_label.setText("示例已更新")

    @staticmethod
    def _preview_parameter_value(name: str, value: str) -> str:
        if name.casefold() == ATTACHMENT_ID_PARAMETER:
            return "<雪花ID>"
        return value or _RANDOM_PLACEHOLDER

    def _request_body(self) -> str:
        parameters = self._body_parameters()
        content_type = self._content_type_edit.text().strip().lower()
        if "json" in content_type:
            payload: dict[str, str] = {}
            for name, value in parameters[:-1]:
                payload[name] = self._preview_parameter_value(
                    name, value
                )
            payload[PARAMETER_NAME] = "payload"
            for name, value in parameters[-1:]:
                payload[name] = self._preview_parameter_value(
                    name, value
                )
            return json.dumps(
                payload, ensure_ascii=False, separators=(",", ":")
            )
        parts = []
        for name, value in parameters:
            if name.casefold() == ATTACHMENT_ID_PARAMETER:
                rendered = "<雪花ID>"
            else:
                rendered = (
                    quote_plus(value) if value else _RANDOM_PLACEHOLDER
                )
            parts.append(f"{quote_plus(name)}={rendered}")
        payload_part = f"{PARAMETER_NAME}=payload"
        if parts:
            parts.insert(len(parts) - 1, payload_part)
        else:
            parts.append(payload_part)
        return "&".join(parts)

    def _query_string(self) -> str:
        parts: list[str] = []
        for name, value in self._query_parameters():
            if name.casefold() == ATTACHMENT_ID_PARAMETER:
                rendered = "<雪花ID>"
            else:
                rendered = (
                    quote_plus(value) if value else _RANDOM_PLACEHOLDER
                )
            parts.append(f"{quote_plus(name)}={rendered}")
        return "&".join(parts)

    def _request_preview_text(self) -> str:
        method = "POST"
        body = self._request_body()
        target = "/shell.php"
        query = self._query_string()
        if query:
            target += "?" + query
        headers = ["Host: target.example"]
        for name, editor in (
            ("Accept", self._accept_edit),
            ("User-Agent", self._user_agent_edit),
            ("Content-Type", self._content_type_edit),
        ):
            value = editor.text().strip()
            if value:
                headers.append(f"{name}: {value}")

        if body:
            headers.append(
                f"Content-Length: {len(body.encode('utf-8'))}"
            )
        headers.append("Connection: keep-alive")
        for row in self._custom_header_rows:
            name, value = row.values()
            if not name or name.lower() in MANAGED_HEADER_NAMES:
                continue
            headers.append(f"{name}: {value}" if value else f"{name}:")

        request = [f"{method} {target} HTTP/1.1", *headers, ""]
        if body:
            request.append(body)
        return "\n".join(request) + "\n"

    def _set_preview_text(self, text: str) -> None:
        self._preview_updating = True
        self._preview.setPlainText(text)
        self._preview_updating = False

    def _on_preview_edited(self) -> None:
        if self._preview_updating:
            return
        self._status_label.setText("已手动修改")

    def _reset(self) -> None:
        self._loading = True
        self._load_defaults()
        self._loading = False
        self._persist_packet()
        show_toast(self, "已恢复默认数据包配置")

    def _save_config(self) -> None:
        self._persist_packet()
        show_toast(self, "请求头配置与请求参数配置已保存", "success")

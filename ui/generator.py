"""WebShell generation page backed by templates in ``resources/templates``."""

from __future__ import annotations

import secrets
from pathlib import Path

from PySide6.QtCore import QTimer, Signal, Qt
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ui.dialogs import BaseDialog, ComboBox, CryptoChainRow
from ui.file_manager import CodeEditor
from ui.widgets import (
    CheckBox,
    field_box,
    make_button,
    show_error_label,
    show_toast,
    titled_card,
)
from domain.configs import (
    COMMUNICATION_MODES,
    PARAMETER_NAME,
    EncryptionStep,
    GeneratorConfig,
)
from services.generator_service import (
    GeneratorError,
    generate,
    payload_template_code,
    payload_template_names,
    save_custom_payload_template,
    save_payload_template,
    validate_custom_template_name,
)
from services.log_service import get_logger

_log = get_logger("generator")

class TemplateComboBox(ComboBox):
    """Payload selector that rescans the template directory when opened."""

    popup_opening = Signal()

    def showPopup(self) -> None:
        self.popup_opening.emit()
        super().showPopup()


class AddTemplateDialog(BaseDialog):
    """添加 Payload 模板：填写名称与代码。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        existing: set[str] | None = None,
        suggested_name: str = "",
        language: str = "PHP",
    ) -> None:
        super().__init__(parent, "添加模板", 560)
        self.values: tuple[str, str] | None = None
        self._existing = existing or set()
        self._language = language

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 22)
        root.setSpacing(14)

        title = QLabel("添加模板")
        title.setObjectName("DialogTitle")
        subtitle = QLabel("填写模板名称与 Payload 代码")
        subtitle.setObjectName("DialogSubtitle")
        root.addWidget(title)
        root.addWidget(subtitle)
        root.addSpacing(2)

        name_label = QLabel("模板名称")
        name_label.setObjectName("FieldLabel")
        self.name_edit = QLineEdit(suggested_name)
        self.name_edit.setMinimumHeight(34)
        root.addWidget(name_label)
        root.addWidget(self.name_edit)

        code_label = QLabel("Payload 代码")
        code_label.setObjectName("FieldLabel")
        self.code_editor = CodeEditor()
        self.code_editor.setFixedHeight(220)
        root.addWidget(code_label)
        root.addWidget(self.code_editor)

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

        self.name_edit.setFocus()

    def _save(self) -> None:
        code = self.code_editor.toPlainText().strip()
        try:
            name = validate_custom_template_name(
                self.name_edit.text(), self._language
            )
        except GeneratorError as exc:
            self._show_error(str(exc))
            return
        if any(name.lower() == item.lower() for item in self._existing):
            self._show_error("模板名称已存在")
            return
        if not code:
            self._show_error("请输入 Payload 代码")
            return
        self.values = (name, code)
        self.accept()

    def _show_error(self, message: str) -> None:
        show_error_label(self.error_label, message)
        self.adjustSize()


class GeneratorPage(QWidget):
    """WebShell generator page backed by files in ``resources/templates``."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._language = "PHP"
        self._preview_manual = False
        self._preview_updating = False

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

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(120)
        self._preview_timer.timeout.connect(self._render_preview)

        self._connect_signals()
        self._load_defaults()

    # ---------- header ----------
    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(3)
        title = QLabel("WebShell 生成")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Payload 设置与流量加密")
        subtitle.setObjectName("PageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles)
        header.addStretch(1)

        reset_btn = make_button("恢复默认", "ghost", 34)
        reset_btn.clicked.connect(self._reset)
        header.addWidget(reset_btn)

        self._generate_btn = make_button("⇩  生成并下载", "primary", 34)
        self._generate_btn.clicked.connect(self._generate_shell)
        header.addWidget(self._generate_btn)
        return header

    # ---------- left configuration ----------
    def _build_config_panel(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(400)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(12)
        layout.addWidget(self._build_output_card())
        layout.addWidget(self._build_communication_card())
        layout.addWidget(self._build_payload_card())
        layout.addWidget(self._build_crypto_card())
        layout.addStretch(1)
        scroll.setWidget(container)
        return scroll

    def _build_communication_card(self) -> QFrame:
        card, layout = titled_card("通信配置")
        self._comm_combo = ComboBox()
        self._comm_combo.addItems(list(COMMUNICATION_MODES))
        layout.addWidget(field_box("方式", self._comm_combo))
        self._password_edit = QLineEdit(
            placeholderText=f"如 {PARAMETER_NAME}"
        )
        layout.addWidget(field_box("连接密码", self._password_edit))
        self._response_code_edit = QLineEdit("200")
        self._response_code_edit.setValidator(QIntValidator(100, 599, self))
        self._response_code_edit.setPlaceholderText("200")
        layout.addWidget(field_box("响应码", self._response_code_edit))

        checks = QHBoxLayout()
        checks.setSpacing(14)
        self._session_cb = CheckBox("Session")
        self._keepalive_cb = CheckBox("长连接")
        checks.addWidget(self._session_cb)
        checks.addWidget(self._keepalive_cb)
        checks.addStretch(1)
        layout.addLayout(checks)
        return card

    def _build_output_card(self) -> QFrame:
        card, layout = titled_card("输出文件")
        self._filename_edit = QLineEdit(placeholderText="repository.php")
        filename_box = QWidget()
        filename_row = QHBoxLayout(filename_box)
        filename_row.setContentsMargins(0, 0, 0, 0)
        filename_row.setSpacing(8)
        filename_row.addWidget(self._filename_edit, 1)
        random_btn = make_button("随机", "ghost", 34)
        random_btn.setToolTip("随机生成文件名")
        random_btn.clicked.connect(self._randomize_filename)
        filename_row.addWidget(random_btn)
        layout.addWidget(field_box("输出文件名", filename_box))
        return card

    def _randomize_filename(self) -> None:
        extension = "jsp" if self._language == "JSP" else "php"
        self._filename_edit.setText(f"{secrets.token_hex(4)}.{extension}")

    def _build_payload_card(self) -> QFrame:
        card, layout = titled_card("Payload 设置")

        language_label = QLabel("脚本语言")
        language_label.setObjectName("FieldLabel")
        layout.addWidget(language_label)

        language_row = QHBoxLayout()
        language_row.setSpacing(6)
        self._language_group = QButtonGroup(self)
        self._language_group.setExclusive(True)
        self._language_buttons: dict[str, QWidget] = {}
        for language in ("PHP", "JSP"):
            button = make_button(language, "ghost", 30)
            button.setObjectName("GeneratorSegment")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            self._language_group.addButton(button)
            language_row.addWidget(button)
            self._language_buttons[language] = button
            button.toggled.connect(
                lambda checked, lang=language: self._on_language_changed(
                    lang, checked
                )
            )
        language_row.addStretch(1)
        layout.addLayout(language_row)

        self._payload_combo = TemplateComboBox()
        self._payload_combo.addItems(payload_template_names("PHP"))

        template_box = QWidget()
        template_row = QHBoxLayout(template_box)
        template_row.setContentsMargins(0, 0, 0, 0)
        template_row.setSpacing(8)
        template_row.addWidget(self._payload_combo, 1)
        add_btn = make_button("添加模板", "ghost", 34)
        add_btn.clicked.connect(self._add_template)
        self._add_template_btn = add_btn
        template_row.addWidget(add_btn)
        layout.addWidget(field_box("Payload 设置", template_box))

        try:
            initial_code = payload_template_code(
                self._payload_combo.currentText(), "PHP"
            )
        except GeneratorError as exc:
            initial_code = f"// {exc}\n"
        self._payload_editor = self._code_editor(initial_code, height=150)
        self._payload_editor.setToolTip("可编辑，保存后写回模板文件")
        code_header = QHBoxLayout()
        code_header.setSpacing(8)
        code_header.addWidget(self._section_label("Payload 代码"))
        code_header.addStretch(1)
        save_btn = make_button("保存", "ghost", 26)
        save_btn.setToolTip("保存当前 Payload 模板")
        save_btn.clicked.connect(self._save_payload_template)
        code_header.addWidget(save_btn)
        layout.addLayout(code_header)
        layout.addWidget(self._payload_editor)
        return card

    def _build_crypto_card(self) -> QFrame:
        card, layout = titled_card("流量加密")

        checks = QHBoxLayout()
        checks.setSpacing(14)
        self._encrypt_request_cb = CheckBox("加密请求内容")
        checks.addWidget(self._encrypt_request_cb)
        checks.addStretch(1)
        layout.addLayout(checks)

        layout.addWidget(self._section_label("加密链"))
        self._crypto_steps: list[CryptoChainRow] = []
        self._steps_layout = QVBoxLayout()
        self._steps_layout.setSpacing(8)
        layout.addLayout(self._steps_layout)

        add_row = QHBoxLayout()
        hint = QLabel("最后一步必须选择一种编码方式")
        hint.setObjectName("PaneHint")
        hint.setWordWrap(False)
        hint.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        add_row.addWidget(hint)
        add_row.addStretch(1)
        add_btn = make_button("+  添加步骤", "ghost", 30)
        add_btn.clicked.connect(lambda: self._add_crypto_step())
        add_row.addWidget(add_btn)
        layout.addLayout(add_row)

        response_checks = QHBoxLayout()
        response_checks.setSpacing(14)
        self._encrypt_response_cb = CheckBox("加密响应内容")
        response_checks.addWidget(self._encrypt_response_cb)
        response_checks.addStretch(1)
        layout.addLayout(response_checks)

        self._response_crypto_combo = ComboBox()
        self._response_crypto_combo.addItems(["gzip"])
        self._response_crypto_combo.setToolTip(
            "gzip：外层为 PK 伪装头 + gzip + ZIP EOCD 尾，响应头为 "
            "application/zip；内层 raw deflate 固定从偏移 137 开始，"
            "无标记、无长度；后缀随机填充至 2-8KB"
        )
        layout.addWidget(
            field_box("响应加密", self._response_crypto_combo)
        )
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
        title = QLabel("生成预览")
        title.setObjectName("GeneratorPreviewTitle")
        header.addWidget(title)
        header.addStretch(1)
        self._status_label = QLabel("等待生成")
        self._status_label.setObjectName("StatusChip")
        header.addWidget(self._status_label)
        layout.addLayout(header)

        summary = QHBoxLayout()
        summary.setSpacing(6)
        self._summary_language = QLabel("PHP")
        self._summary_payload = QLabel("")
        self._summary_transport = QLabel("POST")
        self._summary_mechanism = QLabel("")
        self._summary_crypto = QLabel("无加密")
        for label in (
            self._summary_language,
            self._summary_payload,
            self._summary_transport,
            self._summary_mechanism,
            self._summary_crypto,
        ):
            label.setObjectName("Chip")
            summary.addWidget(label)
        self._summary_mechanism.hide()
        summary.addStretch(1)
        layout.addLayout(summary)

        self._code_preview = CodeEditor(compact_line_numbers=True)
        self._code_preview.setToolTip(
            "可直接编辑，生成并下载会保存当前预览内容"
        )
        layout.addWidget(self._code_preview, 1)
        return card

    # ---------- helpers ----------
    @staticmethod
    def _section_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("GeneratorSectionLabel")
        return label

    @staticmethod
    def _code_editor(text: str, height: int) -> CodeEditor:
        editor = CodeEditor(compact_line_numbers=True)
        editor.setPlainText(text)
        editor.setFixedHeight(height)
        return editor

    # ---------- UI state ----------
    def _connect_signals(self) -> None:
        self._payload_combo.popup_opening.connect(
            self._refresh_template_choices
        )
        self._payload_combo.currentTextChanged.connect(self._on_payload_changed)
        self._comm_combo.currentTextChanged.connect(self._refresh_preview)
        self._password_edit.textChanged.connect(self._refresh_preview)
        self._response_code_edit.textChanged.connect(self._refresh_preview)
        self._session_cb.toggled.connect(
            lambda _checked: self._refresh_preview()
        )
        self._keepalive_cb.toggled.connect(
            lambda _checked: self._refresh_preview()
        )
        self._code_preview.textChanged.connect(self._on_preview_edited)
        self._encrypt_request_cb.toggled.connect(
            lambda _checked: self._refresh_preview()
        )
        self._encrypt_response_cb.toggled.connect(
            self._on_response_encryption_toggled
        )
        self._response_crypto_combo.currentTextChanged.connect(
            lambda _text: self._refresh_preview()
        )

    def _load_defaults(self) -> None:
        self._language_buttons["PHP"].setChecked(True)
        self._language = "PHP"
        self._filename_edit.setText("repository.php")
        self._comm_combo.setCurrentText("POST")
        self._password_edit.setText(PARAMETER_NAME)
        self._response_code_edit.setText("200")
        self._session_cb.setChecked(False)
        self._keepalive_cb.setChecked(False)
        for step in list(self._crypto_steps):
            self._remove_crypto_step(step)
        self._encrypt_request_cb.setChecked(False)
        self._encrypt_response_cb.setChecked(False)
        self._response_crypto_combo.setCurrentText("gzip")
        self._on_response_encryption_toggled(False)
        self._status_label.setText("等待生成")
        self._refresh_template_choices("simple")
        self._on_crypto_chain_changed()
        self._preview_timer.stop()
        self._render_preview()

    def _on_language_changed(self, language: str, checked: bool) -> None:
        if not checked:
            return
        self._language = language
        self._add_template_btn.setEnabled(True)
        self._add_template_btn.setToolTip("")
        current_name = self._filename_edit.text().strip().lower()
        if current_name in (
            "",
            "shell.php",
            "shell.jsp",
            "repository.php",
            "repository.jsp",
        ):
            self._filename_edit.setText(
                f"repository.{language.lower()}"
            )
        self._status_label.setText("等待生成")
        self._refresh_template_choices(force_reload=True)

    def _refresh_template_choices(
        self, select: str | None = None, force_reload: bool = False
    ) -> None:
        previous = self._payload_combo.currentText()
        current = select if select is not None else previous
        names = payload_template_names(self._language)
        self._payload_combo.blockSignals(True)
        self._payload_combo.clear()
        self._payload_combo.addItems(names)
        if names:
            index = self._payload_combo.findText(current)
            self._payload_combo.setCurrentIndex(index if index >= 0 else 0)
        else:
            self._payload_combo.setCurrentIndex(-1)
        self._payload_combo.blockSignals(False)
        selected = self._payload_combo.currentText()
        if force_reload or select is not None or selected != previous:
            self._on_payload_changed(selected)

    def _template_code(self, name: str) -> str:
        if not name:
            return "// 未找到 Payload 模板文件\n"
        try:
            return payload_template_code(name, self._language)
        except GeneratorError as exc:
            return f"// {exc}\n"

    def _on_payload_changed(self, text: str) -> None:
        self._payload_editor.setPlainText(self._template_code(text))
        self._refresh_preview()

    def _save_payload_template(self) -> None:
        name = self._payload_combo.currentText()
        if not name:
            return
        try:
            save_payload_template(
                name, self._payload_editor.toPlainText(), self._language
            )
        except (GeneratorError, OSError) as exc:
            show_toast(self, f"保存模板失败：{exc}", "error")
            return
        self._on_payload_changed(name)
        _log.info(
            "保存 Payload 模板 [%s/%s]", self._language, name
        )
        show_toast(self, f"已保存模板：{name}", "success")

    def _add_template(self) -> None:
        names = payload_template_names(self._language)
        suggested = f"自定义模板 {len(names) + 1}"
        existing = set(names)
        dialog = AddTemplateDialog(
            self, existing, suggested, language=self._language
        )
        if dialog.exec() != QDialog.Accepted or dialog.values is None:
            return
        name, code = dialog.values
        try:
            save_custom_payload_template(name, code, self._language)
        except (GeneratorError, OSError) as exc:
            show_toast(self, f"保存模板失败：{exc}", "error")
            return
        self._refresh_template_choices(name)
        _log.info(
            "添加 Payload 模板 [%s/%s]", self._language, name
        )
        show_toast(self, f"已添加模板：{name}")

    def _add_crypto_step(self, algorithm: str = "AES-CBC") -> None:
        step = CryptoChainRow(algorithm)
        step.changed.connect(self._on_crypto_chain_changed)
        step.remove_requested.connect(self._remove_crypto_step)
        step.move_up_requested.connect(
            lambda row: self._move_crypto_step(row, -1)
        )
        step.move_down_requested.connect(
            lambda row: self._move_crypto_step(row, 1)
        )
        self._crypto_steps.append(step)
        self._steps_layout.addWidget(step)
        self._update_crypto_steps()
        self._on_crypto_chain_changed()

    def _remove_crypto_step(self, step: CryptoChainRow) -> None:
        if step not in self._crypto_steps:
            return
        self._crypto_steps.remove(step)
        self._steps_layout.removeWidget(step)
        step.setParent(None)
        step.deleteLater()
        self._update_crypto_steps()
        self._on_crypto_chain_changed()

    def _move_crypto_step(self, step: CryptoChainRow, delta: int) -> None:
        try:
            index = self._crypto_steps.index(step)
        except ValueError:
            return
        target = index + delta
        if not 0 <= target < len(self._crypto_steps):
            return
        self._crypto_steps[index], self._crypto_steps[target] = (
            self._crypto_steps[target],
            self._crypto_steps[index],
        )
        for row in self._crypto_steps:
            self._steps_layout.removeWidget(row)
        for position, row in enumerate(self._crypto_steps):
            self._steps_layout.insertWidget(position, row)
        self._update_crypto_steps()
        self._on_crypto_chain_changed()

    def _update_crypto_steps(self) -> None:
        total = len(self._crypto_steps)
        for index, step in enumerate(self._crypto_steps):
            step.set_index(index + 1)
            step.set_move_enabled(index > 0, index < total - 1)

    def _encryption_chain(self) -> list[str]:
        return [step.algorithm() for step in self._crypto_steps]

    def _encryption_chain_text(self) -> str:
        chain = self._encryption_chain()
        return " → ".join(chain) if chain else "无加密"

    def _on_crypto_chain_changed(self) -> None:
        enabled = bool(self._crypto_steps)
        was_enabled = self._encrypt_request_cb.isEnabled()
        self._encrypt_request_cb.setEnabled(enabled)
        if not enabled:
            if self._encrypt_request_cb.isChecked():
                self._encrypt_request_cb.blockSignals(True)
                self._encrypt_request_cb.setChecked(False)
                self._encrypt_request_cb.blockSignals(False)
        elif not was_enabled and not self._encrypt_request_cb.isChecked():
            self._encrypt_request_cb.blockSignals(True)
            self._encrypt_request_cb.setChecked(True)
            self._encrypt_request_cb.blockSignals(False)
        self._refresh_preview()

    def _on_response_encryption_toggled(self, checked: bool) -> None:
        self._response_crypto_combo.setEnabled(checked)
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        """Coalesce rapid configuration changes into one preview render."""
        self._preview_timer.start()

    def _render_preview(self) -> None:
        self._summary_language.setText(self._language)
        self._summary_payload.setText(self._payload_combo.currentText())
        self._summary_transport.setText(self._comm_combo.currentText())
        mechanisms = []
        if self._session_cb.isChecked():
            mechanisms.append("Session")
        if self._keepalive_cb.isChecked():
            mechanisms.append("长连接")
        self._summary_mechanism.setText(" · ".join(mechanisms))
        self._summary_mechanism.setVisible(bool(mechanisms))
        self._summary_crypto.setText(self._encryption_chain_text())
        self._set_preview_code(self._render_code())
        self._status_label.setText("等待生成")

    def _set_preview_code(self, code: str) -> None:
        self._preview_updating = True
        self._code_preview.setPlainText(code)
        self._preview_updating = False
        self._preview_manual = False

    def _on_preview_edited(self) -> None:
        if self._preview_updating:
            return
        self._preview_manual = True
        self._status_label.setText("已手动修改")

    def _build_config(self) -> GeneratorConfig:
        payload_name = self._payload_combo.currentText()
        try:
            response_code = int(self._response_code_edit.text())
        except ValueError:
            response_code = 0
        return GeneratorConfig(
            language=self._language,
            communication=self._comm_combo.currentText(),
            payload_name=payload_name,
            payload_code=None,
            encryption_chain=[
                EncryptionStep(step.algorithm(), step.parameter())
                for step in self._crypto_steps
            ],
            encrypt_request=self._encrypt_request_cb.isChecked(),
            response_encryption=(
                self._response_crypto_combo.currentText()
                if self._encrypt_response_cb.isChecked()
                else "none"
            ),
            use_session=self._session_cb.isChecked(),
            keep_alive=self._keepalive_cb.isChecked(),
            connection_password=self._password_edit.text().strip(),
            response_code=response_code,
        )

    def _render_code(self) -> str:
        config = self._build_config()
        if not config.connection_password:
            return "// 连接密码不能为空\n"
        try:
            return generate(config, validate=False)
        except GeneratorError as exc:
            return f"// {exc}\n"

    def _reset(self) -> None:
        self._load_defaults()
        show_toast(self, "已恢复默认生成配置")

    def _generate_shell(self) -> None:
        if self._preview_manual:
            code = self._code_preview.toPlainText()
            if not code.strip():
                self._status_label.setText("生成失败")
                show_toast(self, "预览代码为空", "error")
                return
        else:
            try:
                code = generate(self._build_config(), validate=True)
            except GeneratorError as exc:
                self._status_label.setText("生成失败")
                show_toast(self, str(exc), "error")
                return

        extension = "jsp" if self._language == "JSP" else "php"
        filename = (
            self._filename_edit.text().strip()
            or f"repository.{extension}"
        )
        if not Path(filename).suffix:
            filename += f".{extension}"
        file_filter = (
            "JSP 文件 (*.jsp);;所有文件 (*)"
            if extension == "jsp"
            else "PHP 文件 (*.php);;所有文件 (*)"
        )
        path, _ = QFileDialog.getSaveFileName(
            self,
            "保存 WebShell",
            filename,
            file_filter,
        )
        if not path:
            return
        if not Path(path).suffix:
            path += f".{extension}"
        try:
            Path(path).write_text(code, encoding="utf-8", newline="\n")
        except OSError as exc:
            self._status_label.setText("保存失败")
            show_toast(self, f"保存失败：{exc}", "error")
            return

        self._status_label.setText("已生成")
        _log.info(
            "生成 WebShell [%s]：%s（%d 字节）",
            self._language,
            path,
            len(code.encode("utf-8")),
        )
        show_toast(self, f"已生成：{Path(path).name}", "success")

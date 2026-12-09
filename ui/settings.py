"""设置页：流量代理配置、日志文件管理及应用信息。"""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIntValidator
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from domain.configs import APP_NAME, APP_VERSION
from ui.dialogs import ComboBox, ConfirmDialog
from ui.widgets import (
    CheckBox,
    field_box,
    make_button,
    repolish,
    show_toast,
)
from services.log_service import get_logger
from services.settings_service import (
    DEFAULT_LOG_PATH as _DEFAULT_LOG_PATH,
    AppSettings,
    SettingsService,
    SettingsValidationError,
    clear_log_file,
    default_settings,
    ensure_log_directory,
    format_log_status,
    parse_log_settings,
    parse_proxy_settings,
)

_log = get_logger("settings")


class SettingsPage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings_service = SettingsService()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        titles = QVBoxLayout()
        titles.setSpacing(3)
        title = QLabel("设置")
        title.setObjectName("PageTitle")
        subtitle = QLabel("管理 HTTP 代理、日志文件与应用信息")
        subtitle.setObjectName("PageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        root.addLayout(titles)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        container = QWidget()
        content = QVBoxLayout(container)
        content.setContentsMargins(0, 0, 6, 0)
        content.setSpacing(14)
        content.addWidget(self._build_proxy_card())
        content.addWidget(self._build_log_card())
        content.addWidget(self._build_about_card())
        content.addStretch(1)
        self._scroll.setWidget(container)
        root.addWidget(self._scroll, 1)

        self._error_label = QLabel()
        self._error_label.setObjectName("ErrorLabel")
        self._error_label.setWordWrap(True)
        self._error_label.hide()
        root.addWidget(self._error_label)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        restore_btn = make_button("恢复默认", "ghost", 34)
        restore_btn.clicked.connect(self._restore_defaults)
        save_btn = make_button("保存设置", "primary", 34)
        save_btn.clicked.connect(self._save_settings)
        footer.addWidget(restore_btn)
        footer.addStretch(1)
        footer.addWidget(save_btn)
        root.addLayout(footer)

        self._load_settings()

    # ---------- 流量代理 ----------
    def _build_proxy_card(self) -> QWidget:
        card = QFrame()
        card.setObjectName("SettingsCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel("HTTP 代理")
        title.setObjectName("SettingsTitle")
        self._status_label = QLabel()
        self._status_label.setObjectName("ProxyStatus")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self._status_label)
        layout.addLayout(header)

        desc = QLabel(
            "将客户端 WebShell 请求转发到 HTTP 代理端口，"
            "例如 Burp Suite（127.0.0.1:8080）。"
        )
        desc.setObjectName("SettingsDesc")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        self._enable_cb = CheckBox("启用 HTTP 代理")
        self._enable_cb.toggled.connect(self._update_status)
        layout.addWidget(self._enable_cb)

        divider = QFrame()
        divider.setObjectName("SettingsDivider")
        divider.setFixedHeight(1)
        layout.addWidget(divider)

        self._host_edit = QLineEdit(placeholderText="127.0.0.1")
        self._port_edit = QLineEdit(placeholderText="8080")
        self._port_edit.setValidator(QIntValidator(1, 65535, self))
        for editor in (self._host_edit, self._port_edit):
            editor.setMinimumHeight(34)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.addWidget(field_box("代理地址", self._host_edit), 0, 0)
        grid.addWidget(field_box("代理端口", self._port_edit), 0, 1)
        layout.addLayout(grid)

        self._auth_cb = CheckBox("代理需要认证")
        self._auth_cb.toggled.connect(self._update_auth_state)
        layout.addWidget(self._auth_cb)

        self._user_edit = QLineEdit(placeholderText="代理用户名")
        self._password_edit = QLineEdit(placeholderText="仅当前会话保留")
        self._password_edit.setEchoMode(QLineEdit.Password)
        for editor in (self._user_edit, self._password_edit):
            editor.setMinimumHeight(34)

        auth_row = QHBoxLayout()
        auth_row.setSpacing(12)
        auth_row.addWidget(field_box("用户名", self._user_edit), 1)
        auth_row.addWidget(field_box("密码", self._password_edit), 1)
        layout.addLayout(auth_row)

        hint = QLabel(
            "启用后，资产检测、终端、文件管理和数据库操作发出的 "
            "WebShell 请求都会经过该代理；代理密码仅保留在当前会话。"
        )
        hint.setObjectName("FieldHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self._host_edit.textChanged.connect(self._clear_error)
        self._port_edit.textChanged.connect(self._clear_error)
        return card

    # ---------- 日志文件 ----------
    def _build_log_card(self) -> QWidget:
        card = QFrame()
        card.setObjectName("SettingsCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel("日志文件")
        title.setObjectName("SettingsTitle")
        self._log_status = QLabel()
        self._log_status.setObjectName("SettingsDesc")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self._log_status)
        layout.addLayout(header)

        desc = QLabel("管理本地日志文件路径、日志级别与保留天数。")
        desc.setObjectName("SettingsDesc")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        self._log_enabled_cb = CheckBox("启用本地日志")
        layout.addWidget(self._log_enabled_cb)

        self._log_level_combo = ComboBox()
        self._log_level_combo.addItems(["DEBUG", "INFO", "WARNING", "ERROR"])
        self._log_retention_edit = QLineEdit(placeholderText="14")
        self._log_retention_edit.setValidator(QIntValidator(1, 3650, self))
        for editor in (self._log_retention_edit,):
            editor.setMinimumHeight(34)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.addWidget(field_box("日志级别", self._log_level_combo), 0, 0)
        grid.addWidget(field_box("保留天数", self._log_retention_edit), 0, 1)
        layout.addLayout(grid)

        self._log_path_edit = QLineEdit(placeholderText=_DEFAULT_LOG_PATH)
        self._log_path_edit.setMinimumHeight(34)
        choose_btn = make_button("选择", height=34)
        choose_btn.clicked.connect(self._choose_log_path)
        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        path_row.addWidget(self._log_path_edit, 1)
        path_row.addWidget(choose_btn)
        path_widget = QWidget()
        path_widget.setLayout(path_row)
        path_row.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(field_box("日志文件路径", path_widget))

        hint = QLabel(
            "日志文件仅保存在本机；启用后记录资产检测、终端命令、"
            "文件管理与数据库操作等事件。"
        )
        hint.setObjectName("FieldHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self._open_log_dir_btn = make_button("打开日志目录", "ghost", 30)
        self._open_log_dir_btn.clicked.connect(self._open_log_directory)
        self._clear_log_btn = make_button("清空日志", "rowDanger", 30)
        self._clear_log_btn.clicked.connect(self._clear_log)
        actions.addWidget(self._open_log_dir_btn)
        actions.addWidget(self._clear_log_btn)
        actions.addStretch(1)
        layout.addLayout(actions)

        self._log_path_edit.textChanged.connect(self._on_log_path_changed)
        self._log_retention_edit.textChanged.connect(self._clear_error)
        return card

    def _build_about_card(self) -> QWidget:
        card = QFrame()
        card.setObjectName("SettingsCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(10)

        title = QLabel("应用信息")
        title.setObjectName("SettingsTitle")
        layout.addWidget(title)

        desc = QLabel("当前版本、功能范围与数据说明。")
        desc.setObjectName("SettingsDesc")
        layout.addWidget(desc)

        rows = (
            ("应用名称", APP_NAME),
            ("应用版本", f"v{APP_VERSION} · PySide6 桌面版"),
            (
                "主要功能",
                "资产管理、终端、文件管理、数据库操作、Shell 生成、"
                "请求参数配置与 HTTP 代理",
            ),
            (
                "通信与编码",
                "PHP/JSP Shell；AES-CBC、AES-256-GCM、XOR 加密；"
                "Base64、Base64URL、Base36、Hex 编码；支持 JWT 通信",
            ),
            (
                "数据说明",
                "配置、日志与资产数据保存在本机；连接与操作会向目标"
                "发起真实 HTTP 请求",
            ),
            ("界面主题", "可在侧边栏底部切换深色 / 浅色"),
        )
        for key, value in rows:
            row = QHBoxLayout()
            row.setSpacing(12)
            key_label = QLabel(key)
            key_label.setObjectName("FieldLabel")
            key_label.setFixedWidth(72)
            value_label = QLabel(value)
            value_label.setObjectName("SettingsDesc")
            value_label.setWordWrap(True)
            row.addWidget(key_label, 0, Qt.AlignTop)
            row.addWidget(value_label, 1)
            layout.addLayout(row)

        note = QLabel("仅限授权测试环境使用。")
        note.setObjectName("PlaceholderNote")
        layout.addSpacing(2)
        layout.addWidget(note)
        return card

    # ---------- 状态与持久化 ----------
    def _load_settings(self) -> None:
        config = self._settings_service.load()
        proxy = config.proxy
        self._enable_cb.setChecked(proxy.enabled)
        self._host_edit.setText(proxy.host)
        self._port_edit.setText(str(proxy.port))
        self._auth_cb.setChecked(proxy.auth_enabled)
        self._user_edit.setText(proxy.username)
        self._password_edit.clear()
        self._update_auth_state()
        self._update_status()

        log = config.log
        self._log_enabled_cb.setChecked(log.enabled)
        index = self._log_level_combo.findText(log.level)
        self._log_level_combo.setCurrentIndex(index if index >= 0 else 0)
        self._log_retention_edit.setText(str(log.retention_days))
        self._log_path_edit.setText(log.path)
        self._refresh_log_status()
        if self._settings_service.last_log_error:
            self._show_error(self._settings_service.last_log_error)

    def _save_settings(self) -> None:
        try:
            proxy = parse_proxy_settings(
                host=self._host_edit.text(),
                port_text=self._port_edit.text(),
                enabled=self._enable_cb.isChecked(),
                auth_enabled=self._auth_cb.isChecked(),
                username=self._user_edit.text(),
                password=self._password_edit.text(),
            )
            log = parse_log_settings(
                enabled=self._log_enabled_cb.isChecked(),
                level=self._log_level_combo.currentText(),
                retention_text=self._log_retention_edit.text(),
                path=self._log_path_edit.text(),
            )
        except SettingsValidationError as exc:
            self._show_error(exc.message)
            self._focus_field(exc.field_name)
            return

        self._settings_service.save(AppSettings(proxy=proxy, log=log))
        if self._settings_service.last_log_error:
            self._show_error(self._settings_service.last_log_error)
        else:
            self._clear_error()
        self._update_status()
        self._refresh_log_status()
        _log.info(
            "设置已保存：HTTP代理=%s %s:%s，日志=%s %s（%s）",
            proxy.enabled,
            proxy.host,
            proxy.port,
            log.enabled,
            log.path,
            log.level,
        )
        show_toast(self, "设置已保存", "success")

    def _focus_field(self, field_name: str) -> None:
        widget = {
            "proxy_host": self._host_edit,
            "proxy_port": self._port_edit,
            "proxy_username": self._user_edit,
            "log_retention": self._log_retention_edit,
            "log_path": self._log_path_edit,
        }.get(field_name)
        if widget is not None:
            widget.setFocus()

    def _restore_defaults(self) -> None:
        config = default_settings()
        proxy = config.proxy
        self._enable_cb.setChecked(proxy.enabled)
        self._host_edit.setText(proxy.host)
        self._port_edit.setText(str(proxy.port))
        self._auth_cb.setChecked(proxy.auth_enabled)
        self._user_edit.clear()
        self._password_edit.clear()
        log = config.log
        self._log_enabled_cb.setChecked(log.enabled)
        self._log_level_combo.setCurrentText(log.level)
        self._log_retention_edit.setText(str(log.retention_days))
        self._log_path_edit.setText(log.path)
        self._clear_error()
        self._update_auth_state()
        self._update_status()
        self._refresh_log_status()
        show_toast(self, "已恢复默认设置（未保存）")

    def _update_status(self) -> None:
        enabled = self._enable_cb.isChecked()
        self._status_label.setText("● 已启用" if enabled else "○ 未启用")
        self._status_label.setProperty("active", enabled)
        repolish(self._status_label)

    def _update_auth_state(self) -> None:
        enabled = self._auth_cb.isChecked()
        self._user_edit.setEnabled(enabled)
        self._password_edit.setEnabled(enabled)

    # ---------- 日志文件操作 ----------
    def _on_log_path_changed(self) -> None:
        self._clear_error()
        self._refresh_log_status()

    def _refresh_log_status(self) -> None:
        self._log_status.setText(
            format_log_status(self._log_path_edit.text())
        )

    def _choose_log_path(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "选择日志文件", self._log_path_edit.text().strip()
        )
        if path:
            self._log_path_edit.setText(path)

    def _open_log_directory(self) -> None:
        try:
            directory = ensure_log_directory(self._log_path_edit.text())
        except SettingsValidationError as exc:
            self._show_error(exc.message)
            return
        except OSError as exc:
            self._show_error(f"打开日志目录失败：{exc}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))

    def _clear_log(self) -> None:
        path_text = self._log_path_edit.text().strip()
        if not path_text:
            self._show_error("请先设置日志文件路径")
            return
        dialog = ConfirmDialog(
            self,
            title="清空日志",
            message=f"确定清空日志文件？\n{path_text}",
            confirm_text="清空日志",
        )
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            clear_log_file(path_text)
        except FileNotFoundError:
            self._show_error("日志文件不存在")
            return
        except (OSError, SettingsValidationError) as exc:
            self._show_error(f"清空日志失败：{exc}")
            return
        self._clear_error()
        _log.info("日志文件已清空：%s", path_text)
        self._refresh_log_status()
        show_toast(self, "日志文件已清空", "success")

    def _show_error(self, message: str) -> None:
        self._error_label.setText(message)
        self._error_label.show()

    def _clear_error(self) -> None:
        if self._error_label.isVisible():
            self._error_label.hide()

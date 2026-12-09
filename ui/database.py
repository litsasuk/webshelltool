"""数据库管理页：连接配置、数据库/表浏览与真实 SQL 执行。"""

from __future__ import annotations

from PySide6.QtCore import (
    QRectF,
    QSize,
    Qt,
)
from PySide6.QtGui import (
    QColor,
    QIcon,
    QIntValidator,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ui.dialogs import BaseDialog, ComboBox
from ui.file_manager import CodeEditor
from ui.tasks import Task, TaskRunner
from ui.widgets import (
    PlaceholderView,
    field_box,
    make_button,
    pair_fields,
    repolish,
    show_toast,
)
from domain.models import Asset, AssetStatus
from repositories.asset_repository import AssetStore
from services.database_service import (
    DB_DEFAULT_PORTS,
    DatabaseConfig,
    DatabaseError,
    DatabaseService,
    QueryResult,
)
from services.log_service import get_logger

_ICON_CACHE: dict[str, QIcon] = {}
_log = get_logger("database")


def _database_icon() -> QIcon:
    icon = _ICON_CACHE.get("database")
    if icon is not None:
        return icon

    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#2F55B8"))
    painter.drawEllipse(QRectF(12, 42, 40, 18))
    painter.setBrush(QColor("#4F7DFF"))
    painter.drawRect(QRectF(12, 17, 40, 34))
    painter.setBrush(QColor("#8FB1FF"))
    painter.drawEllipse(QRectF(12, 8, 40, 18))
    painter.setPen(QPen(QColor(255, 255, 255, 80), 2))
    painter.drawLine(12, 36, 52, 36)
    painter.drawLine(12, 48, 52, 48)
    painter.end()

    icon = QIcon(pixmap)
    _ICON_CACHE["database"] = icon
    return icon


def _table_icon() -> QIcon:
    icon = _ICON_CACHE.get("table")
    if icon is not None:
        return icon

    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#F0B45A"))
    painter.drawRoundedRect(QRectF(10, 8, 44, 48), 8, 8)
    painter.setBrush(QColor("#D99630"))
    painter.drawRoundedRect(QRectF(10, 8, 44, 18), 8, 8)
    painter.drawRect(QRectF(10, 18, 44, 8))
    painter.setPen(QPen(QColor(255, 255, 255, 95), 2))
    painter.drawLine(10, 26, 54, 26)
    painter.drawLine(26, 26, 26, 56)
    painter.drawLine(38, 26, 38, 56)
    painter.end()

    icon = QIcon(pixmap)
    _ICON_CACHE["table"] = icon
    return icon


class DatabaseConnectionDialog(BaseDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        store: AssetStore | None = None,
        initial: dict | None = None,
    ) -> None:
        super().__init__(parent, "编辑数据库连接" if initial else "新建数据库连接", 540)
        self.values: dict = {}
        self._assets_by_id: dict[str, Asset] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 22)
        root.setSpacing(14)

        title = QLabel("编辑数据库连接" if initial else "新建数据库连接")
        title.setObjectName("DialogTitle")
        subtitle = QLabel("通过目标资产的 WebShell 配置数据库连接，连接后可浏览数据库与数据表。")
        subtitle.setObjectName("DialogSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)
        root.addSpacing(2)

        online = [
            asset
            for asset in (store.all() if store is not None else [])
            if asset.status is AssetStatus.ONLINE
        ]
        self.asset_combo = ComboBox()
        for asset in online:
            self.asset_combo.addItem(f"{asset.name} · {asset.url}", asset.id)
            self._assets_by_id[asset.id] = asset
        if not online:
            self.asset_combo.addItem("暂无在线资产")
            self.asset_combo.setEnabled(False)

        self.name_edit = QLineEdit(placeholderText="可选，留空自动生成")
        self.type_combo = ComboBox()
        self.type_combo.addItems(list(DB_DEFAULT_PORTS))
        self.port_edit = QLineEdit(placeholderText="3306")
        self.port_edit.setValidator(QIntValidator(1, 65535, self))
        self.user_edit = QLineEdit(placeholderText="root")
        self.password_edit = QLineEdit(placeholderText="密码")
        self.password_edit.setEchoMode(QLineEdit.Password)

        for editor in (
            self.name_edit,
            self.port_edit,
            self.user_edit,
            self.password_edit,
        ):
            editor.setMinimumHeight(34)

        root.addWidget(field_box("目标资产", self.asset_combo))
        root.addWidget(field_box("连接名称", self.name_edit))
        pair_fields(root, "数据库类型", self.type_combo, "端口", self.port_edit)
        pair_fields(root, "用户名", self.user_edit, "密码", self.password_edit)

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
        self._connect_btn = make_button("连接", "primary", 34)
        self._connect_btn.setDefault(True)
        self._connect_btn.clicked.connect(self._submit)
        if not online:
            self._connect_btn.setEnabled(False)
        footer.addWidget(cancel_btn)
        footer.addStretch(1)
        footer.addWidget(self._connect_btn)
        root.addLayout(footer)

        if initial is not None:
            self.name_edit.setText(initial.get("name", ""))
            self.type_combo.setCurrentText(initial.get("db_type", "MySQL"))
            self.port_edit.setText(str(initial.get("port", 3306)))
            self.user_edit.setText(initial.get("username", "root"))
            self.password_edit.setText(initial.get("password", "demo"))
            asset_index = self.asset_combo.findData(initial.get("asset_id", ""))
            if online and asset_index < 0:
                asset_index = 0
            if online and asset_index >= 0:
                self.asset_combo.setCurrentIndex(asset_index)
        else:
            self.type_combo.setCurrentText("MySQL")
            self.port_edit.setText("3306")
            self.user_edit.setText("root")
            self.password_edit.setText("demo")

        self.type_combo.currentTextChanged.connect(self._on_type_changed)
        self.port_edit.textChanged.connect(self._clear_error)
        self.asset_combo.currentIndexChanged.connect(self._clear_error)
        self.user_edit.setFocus()

    @staticmethod
    def _on_type_changed(db_type: str) -> None:
        self.port_edit.setText(str(DB_DEFAULT_PORTS.get(db_type, 3306)))

    def _submit(self) -> None:
        asset_id = self.asset_combo.currentData()
        asset = self._assets_by_id.get(asset_id)
        if asset is None:
            self._show_error("请选择在线的目标资产", self.asset_combo)
            return
        host = "127.0.0.1"
        port_text = self.port_edit.text().strip()
        if not port_text.isdigit() or not 1 <= int(port_text) <= 65535:
            self._show_error("请输入有效端口（1-65535）", self.port_edit)
            return
        db_type = self.type_combo.currentText()
        port = int(port_text)
        name = self.name_edit.text().strip() or f"{db_type} · {host}:{port}"
        self.values = {
            "name": name,
            "asset_id": asset.id,
            "asset_name": asset.name,
            "asset_url": asset.url,
            "db_type": db_type,
            "host": host,
            "port": port,
            "username": self.user_edit.text().strip(),
            "password": self.password_edit.text(),
            "database": "",
        }
        self.accept()

    def _show_error(self, message: str, focus: QWidget | None = None) -> None:
        self.error_label.setText(message)
        self.error_label.show()
        self.adjustSize()
        (focus or self.user_edit).setFocus()

    def _clear_error(self) -> None:
        if self.error_label.isVisible():
            self.error_label.hide()
            self.adjustSize()


class DatabasePage(QWidget):
    def __init__(self, store: AssetStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._store = store
        self._connection: dict | None = None
        self._current_db: str | None = None
        self._service: DatabaseService | None = None
        self._config: DatabaseConfig | None = None
        self._generation = 0
        self._request_seq = 0
        self._callbacks: dict[int, tuple[object, object, int]] = {}
        self._table_seq = 0
        self._query_seq = 0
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
        title = QLabel("数据库管理")
        title.setObjectName("PageTitle")
        self._subtitle = QLabel("通过目标资产的 WebShell 配置数据库连接，执行 SQL 查询")
        self._subtitle.setObjectName("PageSubtitle")
        titles.addWidget(title)
        titles.addWidget(self._subtitle)
        header.addLayout(titles)
        header.addStretch(1)

        self._change_btn = make_button("更换连接", "ghost", 30)
        self._change_btn.clicked.connect(self._open_connection_dialog)
        self._change_btn.hide()
        header.addWidget(self._change_btn)
        root.addLayout(header)

        self._content = QStackedWidget()
        self._empty_view = self._build_empty_view()
        self._workbench = self._build_workbench()
        self._content.addWidget(self._empty_view)
        self._content.addWidget(self._workbench)
        self._content.setCurrentWidget(self._empty_view)
        root.addWidget(self._content, 1)

    # ---------- 界面构建 ----------
    def _build_empty_view(self) -> QWidget:
        view = PlaceholderView(
            "◎",
            "未配置数据库连接",
            "选择在线资产并配置数据库连接，浏览数据库并执行 SQL",
            "新建数据库连接",
            "通过 WebShell 调用 mysql / psql / sqlcmd 客户端",
        )
        view.action_button.clicked.connect(self._open_connection_dialog)
        return view

    def _build_workbench(self) -> QWidget:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(10)
        splitter.addWidget(self._build_browser())
        splitter.addWidget(self._build_workspace())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([250, 900])
        layout.addWidget(splitter)
        return page

    def _build_browser(self) -> QWidget:
        pane = QFrame()
        pane.setObjectName("DbBrowserPane")
        pane.setMinimumWidth(230)
        layout = QVBoxLayout(pane)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        db_header = QHBoxLayout()
        db_header.setSpacing(6)
        db_title = QLabel("数据库")
        db_title.setObjectName("PaneTitle")
        self._db_count = QLabel("0 个")
        self._db_count.setObjectName("PaneHint")
        db_header.addWidget(db_title)
        db_header.addStretch(1)
        db_header.addWidget(self._db_count)
        layout.addLayout(db_header)

        self._db_list = QListWidget()
        self._db_list.setObjectName("DbList")
        self._db_list.setIconSize(QSize(16, 16))
        # 8 rows at the 28px item height defined for DbList in theme.py.
        self._db_list.setFixedHeight(8 * 28)
        self._db_list.currentItemChanged.connect(self._on_database_changed)
        layout.addWidget(self._db_list)

        table_header = QHBoxLayout()
        table_header.setSpacing(6)
        table_title = QLabel("数据表")
        table_title.setObjectName("PaneTitle")
        self._table_count = QLabel("0 张")
        self._table_count.setObjectName("PaneHint")
        table_header.addWidget(table_title)
        table_header.addStretch(1)
        table_header.addWidget(self._table_count)
        layout.addLayout(table_header)

        self._table_list = QListWidget()
        self._table_list.setObjectName("TableList")
        self._table_list.setIconSize(QSize(16, 16))
        self._table_list.itemDoubleClicked.connect(self._query_table)
        layout.addWidget(self._table_list, 1)
        return pane

    def _build_workspace(self) -> QWidget:
        container = QWidget()
        outer = QHBoxLayout(container)
        outer.setContentsMargins(0, 0, 0, 0)

        splitter = QSplitter(Qt.Vertical)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(8)
        splitter.addWidget(self._build_editor_pane())
        splitter.addWidget(self._build_result_pane())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([230, 380])
        outer.addWidget(splitter)
        return container

    def _build_editor_pane(self) -> QWidget:
        pane = QFrame()
        pane.setObjectName("SqlPane")
        layout = QVBoxLayout(pane)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("EditorHeader")
        header.setFixedHeight(46)
        row = QHBoxLayout(header)
        row.setContentsMargins(16, 8, 12, 8)
        row.setSpacing(8)
        title = QLabel("SQL 编辑器")
        title.setObjectName("PaneTitle")
        clear_btn = make_button("清空", "ghost", 28)
        clear_btn.clicked.connect(self._clear_editor)
        run_btn = make_button("▶  执行", "primary", 30)
        run_btn.clicked.connect(self._execute_sql)
        self._run_btn = run_btn
        row.addWidget(title)
        row.addStretch(1)
        row.addWidget(clear_btn)
        row.addWidget(run_btn)
        layout.addWidget(header)

        self._sql_editor = CodeEditor()
        self._sql_editor.setPlaceholderText("输入 SQL 语句，例如 SELECT * FROM users LIMIT 100;")
        layout.addWidget(self._sql_editor, 1)
        return pane

    def _build_result_pane(self) -> QWidget:
        pane = QFrame()
        pane.setObjectName("SqlPane")
        layout = QVBoxLayout(pane)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("EditorHeader")
        header.setFixedHeight(40)
        row = QHBoxLayout(header)
        row.setContentsMargins(16, 6, 12, 6)
        row.setSpacing(8)
        title = QLabel("执行结果")
        title.setObjectName("PaneTitle")
        self._result_status = QLabel("")
        self._result_status.setObjectName("PaneHint")
        row.addWidget(title)
        row.addStretch(1)
        row.addWidget(self._result_status)
        layout.addWidget(header)

        self._result_stack = QStackedWidget()
        self._result_table = QTableWidget()
        self._result_table.setObjectName("SqlResult")
        self._result_table.setAlternatingRowColors(True)
        self._result_table.setShowGrid(False)
        self._result_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._result_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._result_table.setWordWrap(False)
        self._result_table.verticalHeader().setVisible(False)
        self._result_table.horizontalHeader().setStretchLastSection(True)
        self._result_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Interactive
        )

        self._result_message = QLabel("执行 SQL 后在此查看结果")
        self._result_message.setObjectName("SqlMessage")
        self._result_message.setAlignment(Qt.AlignCenter)
        self._result_message.setWordWrap(True)

        self._result_stack.addWidget(self._result_table)
        self._result_stack.addWidget(self._result_message)
        self._result_stack.setCurrentWidget(self._result_message)
        layout.addWidget(self._result_stack, 1)
        return pane

    # ---------- task plumbing ----------
    def _submit(self, fn, on_success, on_error=None) -> None:
        self._request_seq += 1
        request_id = self._request_seq
        self._callbacks[request_id] = (
            on_success,
            on_error,
            self._generation,
        )
        task = Task(fn, request_id)
        task.signals.completed.connect(self._on_task_completed)
        task.signals.failed.connect(self._on_task_failed)
        TaskRunner.start(task)

    def _on_task_completed(self, request_id: int, result) -> None:
        callbacks = self._callbacks.pop(request_id, None)
        if callbacks is None:
            return
        callback, _on_error, generation = callbacks
        if generation != self._generation:
            return
        if callback is not None:
            callback(result)

    def _on_task_failed(self, request_id: int, error: str) -> None:
        callbacks = self._callbacks.pop(request_id, None)
        if callbacks is None:
            return
        _on_success, callback, generation = callbacks
        if generation != self._generation:
            return
        if callback is not None:
            callback(error)
        else:
            show_toast(self, error, "error")

    # ---------- 连接 ----------
    def _open_connection_dialog(self) -> None:
        dialog = DatabaseConnectionDialog(
            self, store=self._store, initial=self._connection
        )
        if dialog.exec() == QDialog.Accepted:
            self._apply_connection(dialog.values)

    def _apply_connection(self, values: dict) -> None:
        asset = self._store.get(values.get("asset_id", ""))
        if asset is None:
            show_toast(self, "目标资产不存在，请重新选择", "error")
            return

        self._generation += 1
        self._callbacks.clear()
        if self._service is not None:
            self._service.disconnect()
        self._connection = values
        self._current_db = None
        self._config = DatabaseConfig(
            db_type=values["db_type"],
            host=values["host"],
            port=int(values["port"]),
            username=values["username"],
            password=values["password"],
            database=values.get("database", ""),
        )
        self._service = DatabaseService(asset)
        service = self._service
        config = self._config
        asset_name = values.get("asset_name", asset.name)

        self._change_btn.show()
        self._subtitle.setText(
            f"通过「{asset_name}」的 WebShell 连接 {values['host']}:{values['port']}"
        )
        self._content.setCurrentWidget(self._workbench)
        self._db_list.clear()
        self._table_list.clear()
        self._db_count.setText("0 个")
        self._table_count.setText("0 张")
        self._show_message("正在连接数据库…")
        self._result_status.setText("连接中…")
        self._run_btn.setEnabled(False)

        preferred = values.get("database", "")

        def connect_task():
            info = service.connect(config)
            databases = service.list_databases()
            if not databases:
                raise DatabaseError(
                    "已连接数据库服务，但未获取到数据库列表；"
                    "请检查账号权限或数据库客户端命令"
                )
            db = preferred if preferred in databases else databases[0]
            tables = service.list_tables(db)
            return info, databases, db, tables

        self._submit(connect_task, self._on_connection_ready, self._on_connection_failed)

    def _on_connection_ready(self, payload) -> None:
        info, databases, db, tables = payload
        if self._connection is not None and info.os_info:
            self._store.set_os_info(
                self._connection.get("asset_id", ""), info.os_info
            )
        self._populate_databases(databases, db)
        self._populate_tables(tables)
        self._current_db = db
        self._result_status.setText("")
        self._run_btn.setEnabled(True)
        table_name = "users" if "users" in tables else (
            tables[0] if tables else None
        )
        if table_name is not None and self._service is not None:
            self._sql_editor.setPlainText(self._service.select_for(table_name))
            self._execute_sql()
        elif not databases:
            self._show_message("当前账号没有可访问的数据库。")
        else:
            self._show_message(
                f"已连接 {info.mode} / {info.platform}，"
                f"数据库 {db or '默认'}"
            )
        show_toast(
            self,
            f"已连接 {self._connection['db_type']} · {self._connection['host']}",
            "success",
        )

    def _on_connection_failed(self, error: str) -> None:
        self._run_btn.setEnabled(False)
        if self._service is not None:
            self._service.disconnect()
        _log.warning("数据库连接失败：%s", error[:500])
        self._show_message(error, True)
        self._result_status.setText("连接失败")
        show_toast(self, f"数据库连接失败：{error[:160]}", "error")

    def _populate_databases(self, databases: list[str], selected: str) -> None:
        self._db_list.blockSignals(True)
        self._db_list.clear()
        selected_index = 0
        for index, name in enumerate(databases):
            item = QListWidgetItem(_database_icon(), name)
            item.setData(Qt.UserRole, name)
            item.setToolTip(f"数据库：{name}")
            self._db_list.addItem(item)
            if name == selected:
                selected_index = index
        if databases:
            self._db_list.setCurrentRow(selected_index)
        self._db_list.blockSignals(False)
        self._db_count.setText(f"{len(databases)} 个")

    def _populate_tables(self, tables: list[str]) -> None:
        self._table_list.clear()
        for name in tables:
            item = QListWidgetItem(_table_icon(), name)
            item.setData(Qt.UserRole, name)
            item.setToolTip("双击执行 SELECT 查询")
            self._table_list.addItem(item)
        self._table_count.setText(f"{len(tables)} 张")

    def _on_database_changed(
        self, current: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        self._table_list.clear()
        self._table_count.setText("0 张")
        if current is None or self._service is None:
            self._current_db = None
            return
        db = current.data(Qt.UserRole)
        self._current_db = db
        self._table_seq += 1
        seq = self._table_seq
        self._query_seq += 1
        self._run_btn.setEnabled(True)
        self._table_count.setText("加载中…")
        self._show_message(f"正在加载数据库 {db} 的数据表…")
        self._result_status.setText("加载中…")
        service = self._service

        self._submit(
            lambda: (db, service.list_tables(db)),
            lambda payload: self._on_tables_loaded(payload, seq, service),
            lambda error: self._on_tables_failed(db, seq, error),
        )

    def _on_tables_loaded(self, payload, seq: int, service) -> None:
        db, tables = payload
        if (
            seq != self._table_seq
            or db != self._current_db
            or service is not self._service
        ):
            return
        self._populate_tables(tables)
        self._show_message(
            f"已切换数据库：{db}"
        )
        self._result_status.setText("")

    def _on_tables_failed(self, db: str, seq: int, error: str) -> None:
        if seq != self._table_seq or db != self._current_db:
            return
        self._table_count.setText("0 张")
        self._show_message(error, True)
        self._result_status.setText("加载失败")
        show_toast(self, f"读取数据表失败：{error[:160]}", "error")

    # ---------- SQL 执行 ----------
    def _query_table(self, item: QListWidgetItem) -> None:
        if item is None or self._current_db is None or self._service is None:
            return
        table_name = item.data(Qt.UserRole)
        self._sql_editor.setPlainText(self._service.select_for(table_name))
        self._execute_sql()

    def _clear_editor(self) -> None:
        self._sql_editor.clear()
        self._result_status.setText("")
        self._show_message("执行 SQL 后在此查看结果")

    def _execute_sql(self) -> None:
        if self._service is None or not self._service.connected:
            self._show_message("请先配置数据库连接并选择数据库。", True)
            self._result_status.setText("执行失败")
            return
        if not self._run_btn.isEnabled():
            return
        if self._current_db is None:
            self._show_message("请先选择数据库。", True)
            self._result_status.setText("执行失败")
            return
        sql = self._sql_editor.toPlainText().strip()
        if not sql:
            self._show_message("请输入 SQL 语句。", True)
            self._result_status.setText("执行失败")
            return

        self._query_seq += 1
        seq = self._query_seq
        db = self._current_db
        service = self._service
        self._run_btn.setEnabled(False)
        self._result_status.setText("执行中…")
        self._show_message("正在执行 SQL…")
        self._submit(
            lambda: service.execute(sql, db),
            lambda result: self._on_query_finished(result, seq, db, service),
            lambda error: self._on_query_failed(error, seq, db, service),
        )

    def _on_query_finished(
        self, result: QueryResult, seq: int, db: str, service
    ) -> None:
        if (
            seq != self._query_seq
            or db != self._current_db
            or service is not self._service
        ):
            return
        self._run_btn.setEnabled(True)
        if result.error:
            self._show_message(result.message, True)
            self._result_status.setText(f"执行失败 · {result.elapsed_ms} ms")
        elif result.columns:
            self._show_table(result)
            self._result_status.setText(
                f"返回 {len(result.rows)} 行 · {result.elapsed_ms} ms"
            )
        else:
            self._show_message(result.message)
            self._result_status.setText(f"执行完成 · {result.elapsed_ms} ms")

    def _on_query_failed(
        self, error: str, seq: int, db: str, service
    ) -> None:
        if (
            seq != self._query_seq
            or db != self._current_db
            or service is not self._service
        ):
            return
        self._run_btn.setEnabled(True)
        self._show_message(error, True)
        self._result_status.setText("执行失败")

    def _show_message(self, text: str, error: bool = False) -> None:
        self._result_message.setText(text)
        self._result_message.setProperty("error", error)
        repolish(self._result_message)
        self._result_stack.setCurrentWidget(self._result_message)

    def _show_table(self, result: QueryResult) -> None:
        table = self._result_table
        table.clear()
        table.setColumnCount(len(result.columns))
        table.setRowCount(len(result.rows))
        table.setHorizontalHeaderLabels(result.columns)
        for row_index, row in enumerate(result.rows):
            for column_index, value in enumerate(row):
                item = QTableWidgetItem(str(value))
                if isinstance(value, (int, float)):
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                table.setItem(row_index, column_index, item)
        table.resizeColumnsToContents()
        self._result_stack.setCurrentWidget(table)

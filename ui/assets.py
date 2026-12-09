"""资源管理页与功能占位页。"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QEvent, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from domain.models import Asset, AssetStatus
from repositories.asset_repository import AssetStore
from services.asset_service import (
    SimulatedStatusMonitor,
    check_asset_target,
    filter_assets,
    supports_remote_check,
)
from services.log_service import get_logger
from ui.dialogs import AssetDialog, ConfirmDialog
from ui.widgets import AssetRow, EmptyState, StatCard, make_button, show_toast

_log = get_logger("assets")


class AssetCheckWorker(QThread):
    checked = Signal(str, bool, int, str, str)

    def __init__(self, asset: Asset, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.asset_id = asset.id
        self._asset = replace(asset)

    def run(self) -> None:
        result = check_asset_target(self._asset)
        self.checked.emit(
            self.asset_id,
            result.ok,
            result.latency_ms,
            result.error,
            result.os_info,
        )


class AssetsPage(QWidget):
    terminal_requested = Signal(object)

    def __init__(
        self,
        store: AssetStore,
        monitor: SimulatedStatusMonitor,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._store = store
        self._monitor = monitor
        self._interest: set[str] = set()
        self._real_workers: dict[str, AssetCheckWorker] = {}
        self._real_notify: set[str] = set()
        self._query = ""
        self._selected_id: str | None = None
        self._row_by_id: dict[str, AssetRow] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)
        root.addLayout(self._build_header())
        root.addLayout(self._build_stats())
        root.addLayout(self._build_filter_bar())

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        container = QWidget()
        self._rows = QVBoxLayout(container)
        self._rows.setContentsMargins(0, 0, 4, 0)
        self._rows.setSpacing(8)
        self._rows.addStretch(1)
        self._scroll.setWidget(container)
        root.addWidget(self._scroll, 1)

        self._search.installEventFilter(self)
        find_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        find_shortcut.setContext(Qt.WindowShortcut)
        find_shortcut.activated.connect(self._focus_search)
        self._find_shortcut = find_shortcut

        self._store.changed.connect(self._reload)
        self._monitor.check_finished.connect(self._on_check_finished)
        self._reload()
        QTimer.singleShot(1200, self._monitor.refresh_all)  # 启动后演示一次状态检测

    def _build_header(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setSpacing(10)

        titles = QVBoxLayout()
        titles.setSpacing(3)
        title = QLabel("资源管理")
        title.setObjectName("PageTitle")
        subtitle = QLabel("添加 WebShell 资产，实时掌握连接状态")
        subtitle.setObjectName("PageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        bar.addLayout(titles)
        bar.addStretch(1)

        self._search = QLineEdit()
        self._search.setObjectName("Search")
        self._search.setPlaceholderText("搜索资产")
        self._search.setToolTip(
            "支持空格分隔多个关键词；匹配名称、地址、备注、类型、"
            "请求方式、状态、操作系统与加密方式"
        )
        self._search.setFixedWidth(230)
        self._search.setMinimumHeight(34)
        self._search.textChanged.connect(self._on_search)

        refresh_btn = make_button("刷新状态", "ghost", 34)
        refresh_btn.clicked.connect(self._refresh_all)

        add_btn = make_button("+  添加资产", "primary", 34)
        add_btn.clicked.connect(self._open_add_dialog)

        bar.addWidget(self._search)
        bar.addWidget(refresh_btn)
        bar.addWidget(add_btn)
        return bar

    def _build_stats(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        self._stats = [
            StatCard("资产总数", "accent"),
            StatCard("在线", "green"),
            StatCard("离线", "red"),
            StatCard("待检测", "amber"),
        ]
        for card in self._stats:
            row.addWidget(card, 1)
        return row

    def _build_filter_bar(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self._filter_hint = QLabel()
        self._filter_hint.setObjectName("FilterHint")
        self._clear_search_btn = make_button("清除筛选", "ghost", 28)
        self._clear_search_btn.setVisible(False)
        self._clear_search_btn.clicked.connect(self._clear_search)
        bar.addWidget(self._filter_hint)
        bar.addStretch(1)
        bar.addWidget(self._clear_search_btn)
        return bar

    def _reload(self) -> None:
        counts = self._store.count_by_status()
        values = (
            sum(counts.values()),
            counts[AssetStatus.ONLINE],
            counts[AssetStatus.OFFLINE],
            counts[AssetStatus.UNKNOWN] + counts[AssetStatus.CHECKING],
        )
        for card, value in zip(self._stats, values):
            card.set_value(value)
        self._rebuild_rows()

    def _rebuild_rows(self) -> None:
        while self._rows.count():
            item = self._rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()  # 立即隐藏并摘除，避免 deleteLater 前出现残影
                widget.setParent(None)
                widget.deleteLater()

        self._row_by_id.clear()
        if self._selected_id and self._store.get(self._selected_id) is None:
            self._selected_id = None

        assets = self._filtered_assets()
        total = len(self._store.all())
        if self._query:
            self._filter_hint.setText(
                f"搜索「{self._query}」 · 匹配 {len(assets)} / {total} 个资产"
            )
        else:
            self._filter_hint.setText(f"共 {total} 个资产")
        self._clear_search_btn.setVisible(bool(self._query))

        if not assets:
            empty = EmptyState(filtered=bool(self._query))
            empty.add_requested.connect(self._open_add_dialog)
            self._rows.addStretch(1)
            self._rows.addWidget(empty)
            self._rows.addStretch(1)
            empty.show()
            return

        for asset in assets:
            row = AssetRow(asset)
            row.selected.connect(self._select_asset)
            row.terminal_requested.connect(self._open_terminal_for_id)
            row.connect_requested.connect(self._connect_asset)
            row.edit_requested.connect(self._edit_asset)
            row.delete_requested.connect(self._delete_asset)
            row.copy_requested.connect(self._copy_asset)
            row.set_selected(asset.id == self._selected_id)
            self._row_by_id[asset.id] = row
            self._rows.addWidget(row)
            row.show()
        self._rows.addStretch(1)

    def _select_asset(self, asset_id: str) -> None:
        if self._store.get(asset_id) is None:
            return
        self._selected_id = asset_id
        for row_id, row in self._row_by_id.items():
            row.set_selected(row_id == asset_id)

    def _open_terminal_for_id(self, asset_id: str) -> None:
        asset = self._store.get(asset_id)
        if asset is None:
            return
        self._select_asset(asset_id)
        self.terminal_requested.emit(asset)

    def _filtered_assets(self) -> list[Asset]:
        return filter_assets(self._store.all(), self._query)

    def _on_search(self, text: str) -> None:
        self._query = text.strip()
        self._rebuild_rows()

    def _clear_search(self) -> None:
        self._search.clear()
        self._search.setFocus()

    def _focus_search(self) -> None:
        if not self.isVisible():
            return
        self._search.setFocus()
        self._search.selectAll()

    def eventFilter(self, obj, event) -> bool:
        if (
            obj is self._search
            and event.type() == QEvent.KeyPress
            and event.key() == Qt.Key_Escape
        ):
            if self._search.text():
                self._search.clear()
                return True
        return super().eventFilter(obj, event)

    def _open_add_dialog(self) -> None:
        dialog = AssetDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        asset = Asset(**dialog.values)
        self._store.add(asset)
        _log.info("添加资产 [%s]：%s", asset.name, asset.url)
        self._search.clear()
        if dialog.mode == "connect":
            self._start_check(asset, notify=True)
        else:
            show_toast(self, f"已保存资产：{asset.name}", "success")

    def _edit_asset(self, asset_id: str) -> None:
        asset = self._store.get(asset_id)
        if asset is None:
            return
        dialog = AssetDialog(self, asset=asset)
        if dialog.exec() != QDialog.Accepted:
            return
        for key, value in dialog.values.items():
            setattr(asset, key, value)
        self._store.update(asset)
        _log.info("更新资产 [%s]：%s", asset.name, asset.url)
        show_toast(self, f"已更新资产：{asset.name}", "success")

    def _delete_asset(self, asset_id: str) -> None:
        asset = self._store.get(asset_id)
        if asset is None:
            return
        dialog = ConfirmDialog(
            self,
            title="删除资产",
            message=f"确定删除资产「{asset.name}」？\n仅移除本地记录，不会对目标服务器产生影响。",
            confirm_text="删除资产",
        )
        if dialog.exec() != QDialog.Accepted:
            return
        if self._selected_id == asset_id:
            self._selected_id = None
        self._interest.discard(asset_id)
        self._real_notify.discard(asset_id)
        self._store.remove(asset_id)
        _log.info("删除资产 [%s]", asset.name)
        show_toast(self, f"已删除资产：{asset.name}", "success")

    def _copy_asset(self, asset_id: str) -> None:
        asset = self._store.get(asset_id)
        if asset is None:
            return
        QGuiApplication.clipboard().setText(asset.url)
        show_toast(self, "地址已复制到剪贴板")

    def _connect_asset(self, asset_id: str) -> None:
        asset = self._store.get(asset_id)
        if asset is None:
            return
        self._start_check(asset, notify=True)

    def _is_real_candidate(self, asset: Asset) -> bool:
        return supports_remote_check(asset)

    def _start_check(self, asset: Asset, notify: bool) -> None:
        if self._is_real_candidate(asset):
            self._start_real_check(asset, notify)
            return
        self._interest.add(asset.id)
        if notify:
            show_toast(self, f"正在验证连接：{asset.name}")
        self._monitor.ping(asset.id)

    def _start_real_check(self, asset: Asset, notify: bool) -> None:
        if asset.id in self._real_workers:
            if notify:
                show_toast(self, f"正在验证连接：{asset.name}")
            return
        self._store.set_status(asset.id, AssetStatus.CHECKING)
        if notify:
            self._real_notify.add(asset.id)
            show_toast(self, f"正在验证连接：{asset.name}")
        worker = AssetCheckWorker(asset, self)
        worker.checked.connect(self._on_real_check_finished)
        worker.finished.connect(
            lambda aid=asset.id, w=worker: self._release_real_worker(aid, w)
        )
        self._real_workers[asset.id] = worker
        worker.start()

    def _release_real_worker(self, asset_id: str, worker: AssetCheckWorker) -> None:
        if self._real_workers.get(asset_id) is worker:
            del self._real_workers[asset_id]
        worker.deleteLater()

    def _on_real_check_finished(
        self,
        asset_id: str,
        online: bool,
        latency_ms: int,
        error: str,
        os_info: str,
    ) -> None:
        notify = asset_id in self._real_notify
        self._real_notify.discard(asset_id)
        asset = self._store.get(asset_id)
        if asset is None:
            return
        if online:
            if os_info:
                self._store.set_os_info(asset_id, os_info)
            self._store.set_status(asset_id, AssetStatus.ONLINE, latency_ms)
            if notify:
                show_toast(
                    self,
                    f"连接成功：{asset.name}（{latency_ms} ms）",
                    "success",
                )
        else:
            self._store.set_status(asset_id, AssetStatus.OFFLINE)
            if notify:
                detail = f" · {error[:100]}" if error else ""
                show_toast(self, f"连接失败：{asset.name}{detail}", "error")

    def _refresh_all(self) -> None:
        for asset in self._store.all():
            if self._is_real_candidate(asset):
                self._start_real_check(asset, notify=False)
            else:
                self._monitor.ping(asset.id)
        show_toast(self, "正在刷新全部资产状态…")

    def _on_check_finished(self, asset_id: str, online: bool) -> None:
        if asset_id not in self._interest:
            return
        self._interest.discard(asset_id)
        asset = self._store.get(asset_id)
        if asset is None:
            return
        if online:
            show_toast(
                self,
                f"连接成功：{asset.name}（{asset.latency_ms} ms）",
                "success",
            )
        else:
            show_toast(self, f"连接失败：{asset.name}", "error")

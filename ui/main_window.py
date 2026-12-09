"""主窗口：侧边栏 + 页面容器。"""

from __future__ import annotations

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from domain.configs import APP_NAME
from domain.models import Asset
from repositories.asset_repository import AssetStore
from services.asset_service import SimulatedStatusMonitor
from ui import theme
from ui.assets import AssetsPage
from ui.database import DatabasePage
from ui.file_manager import FileManagerPage
from ui.generator import GeneratorPage
from ui.packet import PacketPage
from ui.settings import SettingsPage
from ui.sidebar import Sidebar
from ui.terminal import TerminalPage


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        theme.apply_dark_title_bar(self)

        self.store = AssetStore(self)
        self.monitor = SimulatedStatusMonitor(self.store, parent=self)

        central = QWidget()
        central.setObjectName("Root")
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.sidebar = Sidebar()
        self.pages = QStackedWidget()

        self.assets_page = AssetsPage(self.store, self.monitor)
        self.terminal_page = TerminalPage(self.store)
        self.generator_page = GeneratorPage()
        self.packet_page = PacketPage()
        self._pages = [
            self.assets_page,
            self.terminal_page,
            FileManagerPage(self.store),
            DatabasePage(self.store),
            self.generator_page,
            self.packet_page,
            SettingsPage(),
        ]
        for page in self._pages:
            self.pages.addWidget(page)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(28, 22, 28, 24)
        content_layout.addWidget(self.pages)

        root.addWidget(self.sidebar)
        root.addWidget(content, 1)
        self.setCentralWidget(central)

        self.sidebar.nav_changed.connect(self._show_page)
        self.sidebar.theme_toggle_requested.connect(self._toggle_theme)
        self.assets_page.terminal_requested.connect(self._open_terminal)
        self.terminal_page.back_requested.connect(lambda: self._show_page(0))
        self.sidebar.set_dark_mode(theme.get_mode() == theme.THEME_DARK)

        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            width = max(980, min(1240, available.width() - 48))
            height = max(620, min(800, available.height() - 48))
            self.resize(width, height)
            self.setMinimumSize(min(1100, width), min(720, height))
            self.move(
                available.x() + (available.width() - width) // 2,
                available.y() + (available.height() - height) // 2,
            )
        else:
            self.resize(1240, 800)
            self.setMinimumSize(1100, 720)

    def _toggle_theme(self) -> None:
        new_mode = theme.THEME_LIGHT if theme.is_dark() else theme.THEME_DARK
        app = QApplication.instance()
        if app is None:
            return
        theme.apply_theme(app, new_mode, persist=True)
        dark = new_mode == theme.THEME_DARK
        theme.apply_dark_title_bar(self, dark=dark)
        self.sidebar.set_dark_mode(dark)

    def _show_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        self.sidebar.set_current(index)

    def _open_terminal(self, asset: Asset) -> None:
        self.terminal_page.open_asset(asset)
        self._show_page(1)

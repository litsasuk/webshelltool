"""左侧导航栏。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from domain.configs import APP_VERSION
from ui.widgets import make_button

_NAV_ITEMS = [
    ("group", "管理"),
    ("资源管理", "◆"),
    ("group", "控制"),
    ("虚拟终端", "❯"),
    ("文件管理", "▤"),
    ("数据库管理", "◎"),
    ("group", "扩展"),
    ("WebShell 生成", "✦"),
    ("数据包自定义", "⇄"),
    ("group", "系统"),
    ("设置", "⚙\ufe0e"),
]


class Sidebar(QFrame):
    nav_changed = Signal(int)
    theme_toggle_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(224)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 18, 14, 16)
        root.setSpacing(4)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        mark = QLabel("W")
        mark.setObjectName("LogoMark")
        mark.setFixedSize(34, 34)
        mark.setAlignment(Qt.AlignCenter)

        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        name = QLabel("WebShell")
        name.setObjectName("BrandName")
        caption = QLabel("MANAGER · GUI")
        caption.setObjectName("BrandCaption")
        brand_text.addWidget(name)
        brand_text.addWidget(caption)

        brand.addWidget(mark)
        brand.addLayout(brand_text)
        brand.addStretch(1)
        root.addLayout(brand)
        root.addSpacing(18)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: list[QPushButton] = []

        page_index = 0
        for item in _NAV_ITEMS:
            if item[0] == "group":
                root.addSpacing(10)
                label = QLabel(item[1])
                label.setObjectName("NavGroup")
                root.addWidget(label)
                continue

            text, glyph = item
            button = make_button(f"{glyph}    {text}", height=38)
            button.setObjectName("NavButton")
            button.setCheckable(True)
            self._group.addButton(button)
            root.addWidget(button)
            button.clicked.connect(
                lambda _checked=False, i=page_index: self.nav_changed.emit(i)
            )
            self._buttons.append(button)
            page_index += 1

        root.addStretch(1)

        self._theme_button = make_button("", height=34)
        self._theme_button.setObjectName("ThemeToggle")
        self._theme_button.clicked.connect(self.theme_toggle_requested.emit)
        root.addWidget(self._theme_button)
        root.addSpacing(10)

        divider = QFrame()
        divider.setObjectName("SidebarDivider")
        divider.setFixedHeight(1)
        root.addWidget(divider)
        root.addSpacing(8)

        footer = QLabel(
            f"仅限授权测试环境使用\n桌面版 · v{APP_VERSION}"
        )
        footer.setObjectName("SidebarFooter")
        root.addWidget(footer)

        if self._buttons:
            self._buttons[0].setChecked(True)
        self.set_dark_mode(True)

    def set_dark_mode(self, dark: bool) -> None:
        self._theme_button.setText("◐   切换浅色模式" if dark else "◑   切换深色模式")
        self._theme_button.setToolTip(
            "当前为深色界面，点击切换为浅色" if dark else "当前为浅色界面，点击切换为深色"
        )

    def set_current(self, index: int) -> None:
        if 0 <= index < len(self._buttons):
            self._buttons[index].setChecked(True)

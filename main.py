"""WebShell Manager - 桌面版入口。"""

import sys

from PySide6.QtWidgets import QApplication

from services.log_service import get_logger
from services.packet_service import PacketSettingsService
from services.settings_service import SettingsService
from ui import theme
from ui.main_window import MainWindow

_log = get_logger("app")


def main() -> int:
    app = QApplication(sys.argv)
    theme.configure_application(app)
    SettingsService().load()
    PacketSettingsService().load()
    _log.info("应用启动")

    window = MainWindow()
    window.show()
    app.aboutToQuit.connect(lambda: _log.info("应用退出"))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

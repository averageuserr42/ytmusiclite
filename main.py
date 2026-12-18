from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication

from app.runtime import APP_VERSION, get_data_dir, install_exception_hook, setup_logging
from app.single_instance import SingleInstanceGuard
from app.ui.main_window import MainWindow
from app.ui.styles import DARK_STYLESHEET


def main() -> int:
    data_dir = get_data_dir()
    log_path = setup_logging(data_dir)
    install_exception_hook(log_path)

    logger = logging.getLogger("lite_ytm")
    logger.info("Starting Lite YTM %s (data_dir=%s)", APP_VERSION, data_dir)

    app = QApplication(sys.argv)
    app.setApplicationName("Lite YTM")
    app.setApplicationVersion(APP_VERSION)
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(DARK_STYLESHEET)

    guard = SingleInstanceGuard()
    if not guard.try_acquire():
        logger.info("Secondary instance detected; activated existing window and exiting")
        return 0

    window = MainWindow(data_dir=data_dir)
    guard.activate_requested.connect(window._restore_from_tray)
    app.aboutToQuit.connect(guard.release)

    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import logging
import os
import shutil
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path


APP_NAME = "LiteYTM"
APP_VERSION = "1.0.1"


def get_app_dir() -> Path:
    """Returns the application root directory (works in dev and PyInstaller/Nuitka builds)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_data_dir() -> Path:
    """
    Returns writable user data directory:
    - Uses <app_dir>/data if 'portable.txt' exists next to the app.
    - Otherwise uses %APPDATA%/LiteYTM (migrating legacy <app_dir>/data/player.db once if present).
    """
    app_dir = get_app_dir()
    if (app_dir / "portable.txt").is_file():
        data_dir = app_dir / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir

    appdata = os.environ.get("APPDATA")
    if appdata:
        data_dir = Path(appdata) / APP_NAME
    else:
        data_dir = Path.home() / f".{APP_NAME.lower()}"
    data_dir.mkdir(parents=True, exist_ok=True)

    # One-time seamless migration from legacy ./data/player.db so existing playlists are preserved
    legacy_db = app_dir / "data" / "player.db"
    target_db = data_dir / "player.db"
    if legacy_db.is_file() and not target_db.exists():
        try:
            shutil.copy2(legacy_db, target_db)
        except OSError:
            pass

    return data_dir


def setup_logging(data_dir: Path) -> Path:
    """Configures a lightweight rotating file logger in data_dir/app.log."""
    log_path = data_dir / "app.log"
    root = logging.getLogger()
    root.setLevel(logging.INFO)

    # Avoid duplicating handlers if called twice
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        handler = RotatingFileHandler(
            str(log_path),
            maxBytes=1_000_000,
            backupCount=2,
            encoding="utf-8",
        )
        formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        handler.setFormatter(formatter)
        root.addHandler(handler)

    return log_path


def install_exception_hook(log_path: Path) -> None:
    """Logs unhandled exceptions and shows a clean error dialog when running without a console."""
    logger = logging.getLogger("lite_ytm.crash")

    def _handle_exception(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        details = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.critical("Unhandled exception:\n%s", details)
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            if QApplication.instance() is not None:
                QMessageBox.critical(
                    None,
                    "Lite YTM — Unexpected Error",
                    f"An unexpected error occurred:\n{exc_value}\n\nDetails were saved to:\n{log_path}",
                )
        except Exception:
            pass

    sys.excepthook = _handle_exception

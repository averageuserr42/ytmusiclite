from __future__ import annotations

import ctypes
import gc
import logging
import os
import shutil
import sys
import traceback
from ctypes import wintypes
from logging.handlers import RotatingFileHandler
from pathlib import Path


APP_NAME = "LiteYTM"
APP_VERSION = "1.2.1"

# Win32 ProcessPowerThrottling (EcoQoS / Efficiency Mode on Windows 10 1709+ / Windows 11)
_PROCESS_POWER_THROTTLING = 4
_PROCESS_POWER_THROTTLING_CURRENT_VERSION = 1
_PROCESS_POWER_THROTTLING_EXECUTION_SPEED = 0x1
_NORMAL_PRIORITY_CLASS = 0x00000020
_IDLE_PRIORITY_CLASS = 0x00000040


class _PROCESS_POWER_THROTTLING_STATE(ctypes.Structure):
    _fields_ = [
        ("Version", wintypes.DWORD),
        ("ControlMask", wintypes.DWORD),
        ("StateMask", wintypes.DWORD),
    ]


def set_process_eco_mode(enabled: bool, handle: int | None = None) -> bool:
    """
    Toggles Windows EcoQoS (Efficiency Mode) + Idle/Normal priority for a process.
    Used when Lite YTM hides to the system tray so the Python UI yields CPU cores
    to full-screen games while mpv.exe stays strictly at Normal priority.
    Returns True if applied cleanly on Windows, False otherwise.
    """
    if sys.platform != "win32":
        return False
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        proc = ctypes.c_void_p(handle) if handle else k32.GetCurrentProcess()

        # Priority class: Idle in tray (triggers Win11 Efficiency leaf with EcoQoS), Normal when active
        k32.SetPriorityClass.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        k32.SetPriorityClass.restype = wintypes.BOOL
        prio = _IDLE_PRIORITY_CLASS if enabled else _NORMAL_PRIORITY_CLASS
        prio_ok = bool(k32.SetPriorityClass(proc, prio))

        # Power throttling (EcoQoS): execution speed throttling ON in tray, OFF when active
        k32.SetProcessInformation.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        k32.SetProcessInformation.restype = wintypes.BOOL
        state = _PROCESS_POWER_THROTTLING_STATE(
            Version=_PROCESS_POWER_THROTTLING_CURRENT_VERSION,
            ControlMask=_PROCESS_POWER_THROTTLING_EXECUTION_SPEED,
            StateMask=_PROCESS_POWER_THROTTLING_EXECUTION_SPEED if enabled else 0,
        )
        qos_ok = bool(
            k32.SetProcessInformation(
                proc,
                _PROCESS_POWER_THROTTLING,
                ctypes.byref(state),
                ctypes.sizeof(state),
            )
        )
        return prio_ok and qos_ok
    except Exception:
        return False


def trim_process_working_set() -> bool:
    """Releases unused Python/Qt pages back to Windows when hidden in tray during gaming."""
    if sys.platform != "win32":
        return False
    try:
        gc.collect()
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.SetProcessWorkingSetSize.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t]
        k32.SetProcessWorkingSetSize.restype = wintypes.BOOL
        return bool(
            k32.SetProcessWorkingSetSize(k32.GetCurrentProcess(), ctypes.c_size_t(-1), ctypes.c_size_t(-1))
        )
    except Exception:
        return False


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

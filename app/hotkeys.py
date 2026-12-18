from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal
from PySide6.QtWidgets import QApplication


logger = logging.getLogger(__name__)

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000

VK_SPACE = 0x20
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t),
        ("time", wintypes.DWORD),
        ("pt", _POINT),
    ]


if sys.platform == "win32":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    _user32.RegisterHotKey.restype = wintypes.BOOL
    _user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.UnregisterHotKey.restype = wintypes.BOOL
else:
    _user32 = None


class _WinHotkeyEventFilter(QAbstractNativeEventFilter):
    def __init__(self, manager: "GlobalHotkeyManager") -> None:
        super().__init__()
        self._manager = manager

    def nativeEventFilter(self, event_type, message):  # type: ignore[override]
        if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = ctypes.cast(int(message), ctypes.POINTER(_MSG)).contents
                if msg.message == WM_HOTKEY:
                    if self._manager.dispatch(int(msg.wParam)):
                        return True, 0
            except Exception:
                pass
        return False, 0


class GlobalHotkeyManager(QObject):
    """
    Zero-polling Windows global media & gaming hotkeys via Win32 RegisterHotKey.
    Works while minimized to system tray and inside full-screen games without Alt-Tab.
    """

    play_pause_pressed = Signal()
    next_pressed = Signal()
    prev_pressed = Signal()
    volume_up_pressed = Signal()
    volume_down_pressed = Signal()

    # (hotkey_id, modifiers, vk_code, action_name)
    _BINDINGS: tuple[tuple[int, int, int, str], ...] = (
        (1, MOD_NOREPEAT, VK_MEDIA_PLAY_PAUSE, "play_pause"),
        (2, MOD_NOREPEAT, VK_MEDIA_NEXT_TRACK, "next"),
        (3, MOD_NOREPEAT, VK_MEDIA_PREV_TRACK, "prev"),
        (4, MOD_NOREPEAT, VK_MEDIA_STOP, "play_pause"),
        # Fallback shortcuts for compact 60%/65%/TKL keyboards without media keys
        (5, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_SPACE, "play_pause"),
        (6, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_RIGHT, "next"),
        (7, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_LEFT, "prev"),
        (8, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_UP, "vol_up"),
        (9, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_DOWN, "vol_down"),
    )

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._hwnd: int | None = None
        self._registered_ids: dict[int, str] = {}
        self._filter: _WinHotkeyEventFilter | None = None

    def register(self, hwnd: int | None = None) -> list[str]:
        """Registers global hotkeys. Returns list of registered action names."""
        if sys.platform != "win32" or _user32 is None:
            return []

        self.unregister_all()
        self._hwnd = hwnd

        app = QApplication.instance()
        if app is not None:
            self._filter = _WinHotkeyEventFilter(self)
            app.installNativeEventFilter(self._filter)

        registered: list[str] = []
        target_hwnd = wintypes.HWND(hwnd) if hwnd else None
        for hk_id, mods, vk, action in self._BINDINGS:
            if _user32.RegisterHotKey(target_hwnd, hk_id, mods, vk):
                self._registered_ids[hk_id] = action
                registered.append(action)
            else:
                err = ctypes.get_last_error()
                logger.info("Hotkey id=%d (%s) unavailable (WinError=%d)", hk_id, action, err)

        logger.info("Registered %d/%d global hotkeys", len(self._registered_ids), len(self._BINDINGS))
        return registered

    def dispatch(self, hotkey_id: int) -> bool:
        action = self._registered_ids.get(hotkey_id)
        if not action:
            return False
        if action == "play_pause":
            self.play_pause_pressed.emit()
        elif action == "next":
            self.next_pressed.emit()
        elif action == "prev":
            self.prev_pressed.emit()
        elif action == "vol_up":
            self.volume_up_pressed.emit()
        elif action == "vol_down":
            self.volume_down_pressed.emit()
        return True

    def unregister_all(self) -> None:
        if sys.platform == "win32" and _user32 is not None and self._registered_ids:
            target_hwnd = wintypes.HWND(self._hwnd) if self._hwnd else None
            for hk_id in list(self._registered_ids):
                try:
                    _user32.UnregisterHotKey(target_hwnd, hk_id)
                except Exception:
                    pass
            self._registered_ids.clear()

        if self._filter is not None:
            app = QApplication.instance()
            if app is not None:
                app.removeNativeEventFilter(self._filter)
            self._filter = None

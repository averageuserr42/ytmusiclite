from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Qt, Signal
from PySide6.QtWidgets import QApplication


logger = logging.getLogger(__name__)

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3


HOTKEY_ACTIONS: tuple[tuple[str, str], ...] = (
    ("play_pause", "Play / Pause"),
    ("next", "Next track"),
    ("prev", "Previous track"),
    ("vol_up", "Volume +5%"),
    ("vol_down", "Volume -5%"),
    ("mute", "Mute / Unmute"),
    ("duck", "Quick Duck (focus mode)"),
    ("voice_pocket", "Toggle Voice Pocket EQ"),
    ("favorite", "Favorite current track"),
)

DEFAULT_HOTKEYS: dict[str, str] = {
    "play_pause": "Ctrl+Alt+Space",
    "next": "Ctrl+Alt+Right",
    "prev": "Ctrl+Alt+Left",
    "vol_up": "Ctrl+Alt+Up",
    "vol_down": "Ctrl+Alt+Down",
    "mute": "Ctrl+Alt+M",
    "duck": "Ctrl+Alt+D",
    "voice_pocket": "",
    "favorite": "Ctrl+Alt+L",
}


# Canonical key name -> Win32 Virtual-Key code
_KEY_TO_VK: dict[str, int] = {
    "Space": 0x20,
    "Left": 0x25,
    "Up": 0x26,
    "Right": 0x27,
    "Down": 0x28,
    "Insert": 0x2D,
    "Delete": 0x2E,
    "Home": 0x24,
    "End": 0x23,
    "PageUp": 0x21,
    "PageDown": 0x22,
    "Pause": 0x13,
    "Tab": 0x09,
    "Enter": 0x0D,
    "Backspace": 0x08,
    "-": 0xBD,
    "=": 0xBB,
    "[": 0xDB,
    "]": 0xDD,
    ";": 0xBA,
    "'": 0xDE,
    ",": 0xBC,
    ".": 0xBE,
    "/": 0xBF,
    "`": 0xC0,
    "\\": 0xDC,
}
for _ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    _KEY_TO_VK[_ch] = ord(_ch)
for _d in "0123456789":
    _KEY_TO_VK[_d] = ord(_d)
for _f in range(1, 13):
    _KEY_TO_VK[f"F{_f}"] = 0x6F + _f
for _n in range(0, 10):
    _KEY_TO_VK[f"Num{_n}"] = 0x60 + _n

_KEY_TO_VK_LOWER: dict[str, tuple[str, int]] = {k.lower(): (k, v) for k, v in _KEY_TO_VK.items()}

_QT_KEY_TO_NAME: dict[int, str] = {
    int(Qt.Key.Key_Space): "Space",
    int(Qt.Key.Key_Left): "Left",
    int(Qt.Key.Key_Up): "Up",
    int(Qt.Key.Key_Right): "Right",
    int(Qt.Key.Key_Down): "Down",
    int(Qt.Key.Key_Insert): "Insert",
    int(Qt.Key.Key_Delete): "Delete",
    int(Qt.Key.Key_Home): "Home",
    int(Qt.Key.Key_End): "End",
    int(Qt.Key.Key_PageUp): "PageUp",
    int(Qt.Key.Key_PageDown): "PageDown",
    int(Qt.Key.Key_Pause): "Pause",
    int(Qt.Key.Key_Tab): "Tab",
    int(Qt.Key.Key_Return): "Enter",
    int(Qt.Key.Key_Enter): "Enter",
    int(Qt.Key.Key_Backspace): "Backspace",
    int(Qt.Key.Key_Minus): "-",
    int(Qt.Key.Key_Equal): "=",
    int(Qt.Key.Key_BracketLeft): "[",
    int(Qt.Key.Key_BracketRight): "]",
    int(Qt.Key.Key_Semicolon): ";",
    int(Qt.Key.Key_Apostrophe): "'",
    int(Qt.Key.Key_Comma): ",",
    int(Qt.Key.Key_Period): ".",
    int(Qt.Key.Key_Slash): "/",
    int(Qt.Key.Key_QuoteLeft): "`",
    int(Qt.Key.Key_Backslash): "\\",
}
for _i in range(26):
    _QT_KEY_TO_NAME[int(Qt.Key.Key_A) + _i] = chr(ord("A") + _i)
for _i in range(10):
    _QT_KEY_TO_NAME[int(Qt.Key.Key_0) + _i] = str(_i)
for _i in range(12):
    _QT_KEY_TO_NAME[int(Qt.Key.Key_F1) + _i] = f"F{_i + 1}"


def parse_hotkey(combo: str) -> tuple[int, int] | None:
    """
    Parses a human-readable hotkey like 'Ctrl+Alt+D' or 'F8' into (win32_mods, win32_vk).
    Returns None if empty or invalid.
    """
    raw = (combo or "").strip()
    if not raw:
        return None
    parts = [p.strip() for p in raw.split("+") if p.strip()]
    if not parts:
        return None

    mods = MOD_NOREPEAT
    key_part: str | None = None
    for part in parts:
        low = part.lower()
        if low in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif low == "alt":
            mods |= MOD_ALT
        elif low == "shift":
            mods |= MOD_SHIFT
        elif low in ("win", "meta", "super"):
            mods |= MOD_WIN
        else:
            if key_part is not None:
                return None  # Multiple non-modifier keys
            key_part = low

    if not key_part or key_part not in _KEY_TO_VK_LOWER:
        return None
    _canon, vk = _KEY_TO_VK_LOWER[key_part]
    return mods, vk


def normalize_hotkey(combo: str) -> str:
    """Returns canonical string form (e.g. 'ctrl + alt + d' -> 'Ctrl+Alt+D') or '' if invalid."""
    raw = (combo or "").strip()
    if not raw:
        return ""
    parts = [p.strip() for p in raw.split("+") if p.strip()]
    has_ctrl = has_alt = has_shift = has_win = False
    key_canon: str | None = None
    for part in parts:
        low = part.lower()
        if low in ("ctrl", "control"):
            has_ctrl = True
        elif low == "alt":
            has_alt = True
        elif low == "shift":
            has_shift = True
        elif low in ("win", "meta", "super"):
            has_win = True
        elif low in _KEY_TO_VK_LOWER and key_canon is None:
            key_canon = _KEY_TO_VK_LOWER[low][0]
        else:
            return ""
    if not key_canon:
        return ""
    out: list[str] = []
    if has_ctrl:
        out.append("Ctrl")
    if has_alt:
        out.append("Alt")
    if has_shift:
        out.append("Shift")
    if has_win:
        out.append("Win")
    out.append(key_canon)
    return "+".join(out)


def format_qt_key_event(modifiers: Qt.KeyboardModifier, key: int) -> str | None:
    """Converts a Qt key event into a canonical hotkey string, or None for bare modifier presses."""
    key_name = _QT_KEY_TO_NAME.get(int(key))
    if not key_name:
        return None
    parts: list[str] = []
    if modifiers & Qt.KeyboardModifier.ControlModifier:
        parts.append("Ctrl")
    if modifiers & Qt.KeyboardModifier.AltModifier:
        parts.append("Alt")
    if modifiers & Qt.KeyboardModifier.ShiftModifier:
        parts.append("Shift")
    # Avoid bare typing keys (A-Z / 0-9 / Space) without modifiers; allow bare F1-F12 / Pause / Insert
    is_safe_bare = key_name.startswith("F") and key_name[1:].isdigit() or key_name in ("Pause", "Insert")
    if not parts and not is_safe_bare:
        return None
    parts.append(key_name)
    return "+".join(parts)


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
    Zero-polling Windows global media & customizable gaming hotkeys via Win32 RegisterHotKey.
    Works while minimized to system tray and inside full-screen games without Alt-Tab.
    """

    play_pause_pressed = Signal()
    next_pressed = Signal()
    prev_pressed = Signal()
    volume_up_pressed = Signal()
    volume_down_pressed = Signal()
    mute_pressed = Signal()
    duck_pressed = Signal()
    voice_pocket_pressed = Signal()
    favorite_pressed = Signal()

    # Dedicated hardware media keys always registered automatically
    _MEDIA_KEYS: tuple[tuple[int, int, str], ...] = (
        (1, VK_MEDIA_PLAY_PAUSE, "play_pause"),
        (2, VK_MEDIA_NEXT_TRACK, "next"),
        (3, VK_MEDIA_PREV_TRACK, "prev"),
        (4, VK_MEDIA_STOP, "play_pause"),
    )

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._hwnd: int | None = None
        self._registered_ids: dict[int, str] = {}
        self._custom_status: dict[str, bool] = {}
        self._bindings: dict[str, str] = dict(DEFAULT_HOTKEYS)
        self._filter: _WinHotkeyEventFilter | None = None

    @property
    def bindings(self) -> dict[str, str]:
        return dict(self._bindings)

    @property
    def registration_status(self) -> dict[str, bool]:
        return dict(self._custom_status)

    def register(self, hwnd: int | None = None, bindings: dict[str, str] | None = None) -> dict[str, bool]:
        """Registers hardware media keys + custom bindings. Returns {action: success} for custom bindings."""
        if bindings is not None:
            merged = dict(DEFAULT_HOTKEYS)
            for action, _label in HOTKEY_ACTIONS:
                if action in bindings:
                    merged[action] = normalize_hotkey(str(bindings[action] or ""))
            self._bindings = merged

        if sys.platform != "win32" or _user32 is None:
            return {}

        self.unregister_all()
        self._hwnd = hwnd
        self._custom_status = {}

        app = QApplication.instance()
        if app is not None:
            self._filter = _WinHotkeyEventFilter(self)
            app.installNativeEventFilter(self._filter)

        target_hwnd = wintypes.HWND(hwnd) if hwnd else None

        # 1. Hardware media keys
        for hk_id, vk, action in self._MEDIA_KEYS:
            if _user32.RegisterHotKey(target_hwnd, hk_id, MOD_NOREPEAT, vk):
                self._registered_ids[hk_id] = action
            else:
                logger.info("Hardware media key id=%d (%s) busy (WinError=%d)", hk_id, action, ctypes.get_last_error())

        # 2. User-configurable custom shortcuts
        next_id = 10
        for action, _label in HOTKEY_ACTIONS:
            combo = self._bindings.get(action, "")
            if not combo:
                continue
            parsed = parse_hotkey(combo)
            if not parsed:
                self._custom_status[action] = False
                continue
            mods, vk = parsed
            if _user32.RegisterHotKey(target_hwnd, next_id, mods, vk):
                self._registered_ids[next_id] = action
                self._custom_status[action] = True
            else:
                self._custom_status[action] = False
                logger.warning(
                    "Custom hotkey '%s' for '%s' could not be registered (WinError=%d)",
                    combo,
                    action,
                    ctypes.get_last_error(),
                )
            next_id += 1

        logger.info("Registered %d global hotkeys", len(self._registered_ids))
        return dict(self._custom_status)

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
        elif action == "mute":
            self.mute_pressed.emit()
        elif action == "duck":
            self.duck_pressed.emit()
        elif action == "voice_pocket":
            self.voice_pocket_pressed.emit()
        elif action == "favorite":
            self.favorite_pressed.emit()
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

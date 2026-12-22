from __future__ import annotations

import ctypes
import glob
import json
import os
import shutil
import subprocess
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from app.runtime import get_app_dir, set_process_eco_mode


# ── Windows Overlapped Named Pipe Client (Zero external deps, deadlock-free) ──

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
FILE_FLAG_OVERLAPPED = 0x40000000
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
ERROR_IO_PENDING = 997
ERROR_BROKEN_PIPE = 109
ERROR_OPERATION_ABORTED = 995
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102
INFINITE = 0xFFFFFFFF


class _OVERLAPPED(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_size_t),
        ("InternalHigh", ctypes.c_size_t),
        ("Offset", wintypes.DWORD),
        ("OffsetHigh", wintypes.DWORD),
        ("hEvent", wintypes.HANDLE),
    ]


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HANDLE,
]
_kernel32.CreateFileW.restype = wintypes.HANDLE

_kernel32.CreateEventW.argtypes = [
    ctypes.c_void_p,
    wintypes.BOOL,
    wintypes.BOOL,
    wintypes.LPCWSTR,
]
_kernel32.CreateEventW.restype = wintypes.HANDLE

_kernel32.ReadFile.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
    ctypes.POINTER(_OVERLAPPED),
]
_kernel32.ReadFile.restype = wintypes.BOOL

_kernel32.WriteFile.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD),
    ctypes.POINTER(_OVERLAPPED),
]
_kernel32.WriteFile.restype = wintypes.BOOL

_kernel32.GetOverlappedResult.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(_OVERLAPPED),
    ctypes.POINTER(wintypes.DWORD),
    wintypes.BOOL,
]
_kernel32.GetOverlappedResult.restype = wintypes.BOOL

_kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_kernel32.WaitForSingleObject.restype = wintypes.DWORD

_kernel32.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(_OVERLAPPED)]
_kernel32.CancelIoEx.restype = wintypes.BOOL

_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CloseHandle.restype = wintypes.BOOL


class WinNamedPipe:
    """Full-duplex Windows Named Pipe wrapper using overlapped I/O."""

    def __init__(self, pipe_path: str) -> None:
        self._pipe_path = pipe_path
        self._handle: int | None = None
        self._write_lock = threading.Lock()
        self._closed = False

    def connect(self, timeout: float = 8.0) -> None:
        deadline = time.monotonic() + timeout
        last_err = 0
        while time.monotonic() < deadline:
            handle = _kernel32.CreateFileW(
                self._pipe_path,
                GENERIC_READ | GENERIC_WRITE,
                0,
                None,
                OPEN_EXISTING,
                FILE_FLAG_OVERLAPPED,
                None,
            )
            if handle != INVALID_HANDLE_VALUE and handle != 0:
                self._handle = handle
                self._closed = False
                return
            last_err = ctypes.get_last_error()
            time.sleep(0.05)
        raise TimeoutError(f"Couldn't connect to mpv IPC ({self._pipe_path}), WinError={last_err}")

    def write(self, data: bytes) -> None:
        if self._closed or self._handle is None:
            return
        with self._write_lock:
            if self._closed or self._handle is None:
                return
            event = _kernel32.CreateEventW(None, True, False, None)
            if not event:
                raise OSError(ctypes.get_last_error(), "CreateEventW failed")
            try:
                ov = _OVERLAPPED()
                ov.hEvent = event
                written = wintypes.DWORD(0)
                ok = _kernel32.WriteFile(
                    self._handle,
                    data,
                    len(data),
                    ctypes.byref(written),
                    ctypes.byref(ov),
                )
                if not ok:
                    err = ctypes.get_last_error()
                    if err != ERROR_IO_PENDING:
                        raise OSError(err, "WriteFile failed")
                    wait_res = _kernel32.WaitForSingleObject(event, 3000)
                    if wait_res != WAIT_OBJECT_0:
                        _kernel32.CancelIoEx(self._handle, ctypes.byref(ov))
                        raise TimeoutError("mpv IPC write timeout")
                    if not _kernel32.GetOverlappedResult(self._handle, ctypes.byref(ov), ctypes.byref(written), False):
                        raise OSError(ctypes.get_last_error(), "GetOverlappedResult(write) failed")
            finally:
                _kernel32.CloseHandle(event)

    def read(self, buf_size: int = 8192) -> bytes:
        if self._closed or self._handle is None:
            return b""
        event = _kernel32.CreateEventW(None, True, False, None)
        if not event:
            raise OSError(ctypes.get_last_error(), "CreateEventW failed")
        try:
            buf = ctypes.create_string_buffer(buf_size)
            ov = _OVERLAPPED()
            ov.hEvent = event
            read_bytes = wintypes.DWORD(0)
            ok = _kernel32.ReadFile(
                self._handle,
                buf,
                buf_size,
                ctypes.byref(read_bytes),
                ctypes.byref(ov),
            )
            if not ok:
                err = ctypes.get_last_error()
                if err == ERROR_BROKEN_PIPE or err == ERROR_OPERATION_ABORTED:
                    return b""
                if err != ERROR_IO_PENDING:
                    raise OSError(err, "ReadFile failed")
                while not self._closed:
                    wait_res = _kernel32.WaitForSingleObject(event, 250)
                    if wait_res == WAIT_OBJECT_0:
                        break
                    if wait_res != WAIT_TIMEOUT:
                        return b""
                if self._closed:
                    _kernel32.CancelIoEx(self._handle, ctypes.byref(ov))
                    return b""
                if not _kernel32.GetOverlappedResult(self._handle, ctypes.byref(ov), ctypes.byref(read_bytes), False):
                    err = ctypes.get_last_error()
                    if err in (ERROR_BROKEN_PIPE, ERROR_OPERATION_ABORTED):
                        return b""
                    raise OSError(err, "GetOverlappedResult(read) failed")
            return buf.raw[: read_bytes.value]
        finally:
            _kernel32.CloseHandle(event)

    def close(self) -> None:
        self._closed = True
        handle = self._handle
        self._handle = None
        if handle is not None:
            try:
                _kernel32.CancelIoEx(handle, None)
            except Exception:
                pass
            _kernel32.CloseHandle(handle)


def find_mpv_executable() -> str | None:
    """Finds mpv.exe in bundled ./bin, PATH, or standard Windows/winget installation folders."""
    bundled = get_app_dir() / "bin" / "mpv.exe"
    if bundled.is_file():
        return str(bundled)

    direct = shutil.which("mpv") or shutil.which("mpv.exe")
    if direct:
        return direct

    local_app = os.environ.get("LOCALAPPDATA", "")
    prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    prog_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    candidates: list[str] = [
        os.path.join(prog_files, "MPV Player", "mpv.exe"),
        os.path.join(prog_files, "mpv", "mpv.exe"),
        os.path.join(prog_files_x86, "MPV Player", "mpv.exe"),
        os.path.join(local_app, "Microsoft", "WinGet", "Links", "mpv.exe"),
        os.path.join(local_app, "Programs", "mpv", "mpv.exe"),
    ]

    # Check winget shinchiro.mpv package folder
    winget_pkgs = os.path.join(local_app, "Microsoft", "WinGet", "Packages")
    if os.path.isdir(winget_pkgs):
        candidates.extend(glob.glob(os.path.join(winget_pkgs, "*mpv*", "**", "mpv.exe"), recursive=True))
        candidates.extend(glob.glob(os.path.join(winget_pkgs, "*mpv*", "mpv.exe")))

    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def build_audio_filters(voice_pocket: bool = False, voice_pocket_db: int = 5, loudnorm: bool = False) -> list[str]:
    """Builds lightweight FFmpeg/lavfi audio filters executed natively inside mpv (~0.1% CPU)."""
    filters: list[str] = []
    if voice_pocket:
        cut = max(2, min(10, abs(int(voice_pocket_db))))
        # Gentle bell cut centered at 2.2 kHz (Q=1.0) opens space for human speech (1.2-3.8 kHz)
        filters.append(f"lavfi=[equalizer=f=2200:t=q:w=1.0:g=-{cut}]")
    if loudnorm:
        # Single-pass real-time dynamic normalizer so loud/quiet YouTube uploads stay balanced
        filters.append("lavfi=[dynaudnorm=f=150:g=15:p=0.9]")
    return filters


class MpvEngine(QObject):
    """Ultra-lightweight headless mpv audio engine controlled over Named Pipe IPC."""

    position_changed = Signal(float)
    duration_changed = Signal(float)
    pause_changed = Signal(bool)
    volume_changed = Signal(int)
    buffering_changed = Signal(bool)
    track_ended = Signal(str, str)  # reason ('eof', 'stop', 'error'), detail
    error_occurred = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._process: subprocess.Popen[bytes] | None = None
        self._pipe: WinNamedPipe | None = None
        self._pipe_name = f"\\\\.\\pipe\\lite_ytm_mpv_{os.getpid()}"
        self._reader_thread: threading.Thread | None = None
        self._running = False
        self._req_id = 0
        self._last_pos_emit = 0.0
        self._last_error_log = ""
        self._audio_filters: list[str] = []

    @property
    def is_running(self) -> bool:
        return self._running and self._process is not None and self._process.poll() is None

    def start(self) -> None:
        if self.is_running:
            return

        mpv_exe = find_mpv_executable()
        if not mpv_exe:
            raise FileNotFoundError(
                "mpv.exe not found. Install it with: winget install shinchiro.mpv"
            )

        args = [
            mpv_exe,
            "--idle=yes",
            "--no-video",
            "--vid=no",
            "--no-terminal",
            "--force-window=no",
            "--audio-display=no",
            "--ytdl=no",
            "--keep-open=no",
            "--cache=yes",
            "--demuxer-max-bytes=8MiB",
            "--demuxer-max-back-bytes=2MiB",
            "--demuxer-readahead-secs=15",
            f"--input-ipc-server={self._pipe_name}",
        ]

        # Always run mpv.exe at Normal priority (never inherit EcoQoS/Idle from tray-throttled UI)
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | 0x00000020
        self._process = subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags,
        )
        proc_handle = getattr(self._process, "_handle", None)
        if proc_handle:
            set_process_eco_mode(False, handle=int(proc_handle))

        self._pipe = WinNamedPipe(self._pipe_name)
        self._pipe.connect(timeout=8.0)
        self._running = True

        self._reader_thread = threading.Thread(target=self._read_loop, name="mpv-ipc-reader", daemon=True)
        self._reader_thread.start()

        # Subscribe to essential properties & error logs
        self._send(["request_log_messages", "error"])
        self._send(["observe_property", 1, "time-pos"])
        self._send(["observe_property", 2, "duration"])
        self._send(["observe_property", 3, "pause"])
        self._send(["observe_property", 4, "volume"])
        self._send(["observe_property", 5, "paused-for-cache"])
        if self._audio_filters:
            self._send(["set_property", "af", ",".join(self._audio_filters)])

    def stop_engine(self) -> None:
        self._running = False
        try:
            self._send(["quit"])
        except Exception:
            pass
        if self._pipe is not None:
            self._pipe.close()
            self._pipe = None
        if self._process is not None:
            try:
                self._process.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                self._process.kill()
            self._process = None

    def _send(self, command: list[Any]) -> None:
        if not self._pipe:
            return
        self._req_id += 1
        payload = (json.dumps({"command": command, "request_id": self._req_id}) + "\n").encode("utf-8")
        try:
            self._pipe.write(payload)
        except Exception as exc:
            if self._running:
                self.error_occurred.emit(f"mpv IPC error: {exc}")

    def load_url(self, stream_url: str, http_headers: dict[str, str] | None = None) -> None:
        if not self.is_running:
            self.start()

        self._last_error_log = ""
        if http_headers:
            ua = http_headers.get("User-Agent") or http_headers.get("user-agent")
            if ua:
                self._send(["set_property", "user-agent", ua])
            extra = [f"{k}: {v}" for k, v in http_headers.items() if k.lower() != "user-agent"]
            if extra:
                self._send(["set_property", "http-header-fields", extra])

        self._send(["set_property", "pause", False])
        self._send(["loadfile", stream_url, "replace"])

    def set_pause(self, paused: bool) -> None:
        if self.is_running:
            self._send(["set_property", "pause", bool(paused)])

    def toggle_pause(self) -> None:
        if self.is_running:
            self._send(["cycle", "pause"])

    def stop_playback(self) -> None:
        if self.is_running:
            self._send(["stop"])

    def seek_absolute(self, seconds: float) -> None:
        if self.is_running:
            self._last_pos_emit = 0.0
            self._send(["seek", max(0.0, float(seconds)), "absolute"])

    def seek_relative(self, delta_seconds: float) -> None:
        if self.is_running:
            self._last_pos_emit = 0.0
            self._send(["seek", float(delta_seconds), "relative"])

    def set_volume(self, volume: int) -> None:
        if self.is_running:
            clamped = max(0, min(130, int(volume)))
            self._send(["set_property", "volume", clamped])

    def set_mute(self, muted: bool) -> None:
        if self.is_running:
            self._send(["set_property", "mute", bool(muted)])

    def set_audio_filters(self, filters: list[str]) -> None:
        self._audio_filters = list(filters)
        if self.is_running:
            self._send(["set_property", "af", ",".join(self._audio_filters)])

    # ── Event Loop ─────────────────────────────────────────────────────────

    def _read_loop(self) -> None:
        buffer = b""
        while self._running and self._pipe is not None:
            try:
                chunk = self._pipe.read(8192)
            except Exception:
                break
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    msg = json.loads(line.decode("utf-8", errors="replace"))
                except json.JSONDecodeError:
                    continue
                self._handle_event(msg)

    def _handle_event(self, msg: dict[str, Any]) -> None:
        event = msg.get("event")
        if event == "property-change":
            name = msg.get("name")
            data = msg.get("data")
            if name == "time-pos" and isinstance(data, (int, float)):
                # Throttle UI updates to ~4 Hz to keep CPU & UI overhead tiny
                now = time.monotonic()
                if now - self._last_pos_emit >= 0.25:
                    self._last_pos_emit = now
                    self.position_changed.emit(float(data))
            elif name == "duration" and isinstance(data, (int, float)):
                self.duration_changed.emit(float(data))
            elif name == "pause" and isinstance(data, bool):
                self.pause_changed.emit(data)
            elif name == "volume" and isinstance(data, (int, float)):
                self.volume_changed.emit(int(round(data)))
            elif name == "paused-for-cache" and isinstance(data, bool):
                self.buffering_changed.emit(data)
        elif event == "log-message":
            text = str(msg.get("text") or "").strip()
            prefix = str(msg.get("prefix") or "")
            if text:
                self._last_error_log = f"[{prefix}] {text}" if prefix else text
        elif event == "end-file":
            reason = str(msg.get("reason") or "unknown")
            file_err = str(msg.get("file_error") or "")
            detail = self._last_error_log or file_err
            self.track_ended.emit(reason, detail)
        elif event == "file-loaded":
            self._last_pos_emit = 0.0
            self.buffering_changed.emit(False)

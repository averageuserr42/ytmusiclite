# Lite YTM — Architecture & Engineering Notes

This document explains how **Lite YTM** is structured, why specific technical choices were made, and how its low-resource guarantees are achieved on Windows.

---

## 1. Design Goals & Resource Budget

Lite YTM was built for one primary scenario: **playing YouTube / YouTube Music audio in the background while gaming on Windows** without sacrificing RAM, CPU, or GPU frame pacing.

| Metric | Target | Measured (v1.2.1) |
| :--- | :--- | :--- |
| Warm startup to visible window (`LiteYTM.exe`) | < 1.5 s | **~0.98 s** (`984 ms`) |
| Total RAM in system tray (UI + `mpv`) | < 90 MB | **~72 MB** (`31 MB` UI + `40.5 MB` `mpv`) |
| CPU usage during playback | < 1% | **< 1%** |
| GPU usage in system tray | 0% | **0%** (Qt window hidden, `--no-video --vid=no`) |

---

## 2. High-Level Architecture

The application strictly separates **UI**, **Playback/Queue State**, **Metadata & Stream Resolution**, and **Audio Decoding** (following the classic decoupled design of players like `foobar2000` and `AIMP`):

```mermaid
flowchart TD
    subgraph UI["UI Layer (PySide6-Essentials)"]
        MW["MainWindow + TrackRowDelegate + Custom Vector Icons"]
        TRAY["QSystemTrayIcon (0% GPU Hidden Mode)"]
        HK["GlobalHotkeyManager (Win32 RegisterHotKey)"]
        SI["SingleInstanceGuard (QLocalServer)"]
    end

    subgraph Core["Application Core"]
        QM["QueueManager (Queue, Shuffle, Repeat, Prefetch, Auto-Skip)"]
        ST["Storage (SQLite: playlists, unavailable state, session)"]
        YT["YouTubeService (Lazy ytmusicapi + yt-dlp + TTL Cache)"]
        UP["Updater (SHA-256 Verified yt-dlp.exe Downloader)"]
    end

    subgraph Engine["Headless Media Process"]
        MPV["mpv.exe --no-video --vid=no (WASAPI Audio Output)"]
    end

    MW <--> QM
    TRAY <--> MW
    HK --> MW
    SI --> MW
    QM <--> ST
    QM --> YT
    MW --> UP
    UP -. "updates bin/yt-dlp.exe" .-> YT
    QM -- "Win32 Overlapped Named Pipe IPC" --> MPV
    MPV -- "JSON events (time-pos, duration, end-file)" --> QM
```

---

## 3. Module Map

| File | Responsibility |
| :--- | :--- |
| `main.py` | Entry point: resolves data dir, initializes rotating logger + crash hook, enforces single instance, launches `MainWindow`. |
| `app/runtime.py` | Frozen/dev path resolution (`%APPDATA%\LiteYTM` vs `portable.txt`), legacy DB migration, rotating `app.log`, global `sys.excepthook`, Windows EcoQoS (`SetProcessInformation`) & working-set trimming. |
| `app/single_instance.py` | `QLocalServer` / `QLocalSocket` guard that forwards `"ACTIVATE"` to an existing process and exits secondary launches. |
| `app/hotkeys.py` | Pure `ctypes` Win32 `RegisterHotKey` + `QAbstractNativeEventFilter` for hardware media keys and 9 customizable gaming hotkeys (including Favorite) without background polling. |
| `app/mpv_engine.py` | Spawns headless `mpv.exe` (`CREATE_NO_WINDOW`), applies `lavfi` audio filters (`Voice Pocket EQ`, `dynaudnorm`), and communicates via full-duplex Overlapped Named Pipe IPC. |
| `app/yt_service.py` | Lazy-loaded `ytmusicapi` search, URL/playlist metadata extraction, 25-minute bounded stream URL cache, JS-runtime auto-detection, and optional external `yt-dlp.exe` execution. |
| `app/updater.py` | Downloads latest `yt-dlp.exe` from GitHub Releases, verifies SHA-256 against `SHA2-256SUMS`, and performs atomic replacement (`os.replace`). |
| `app/queue_manager.py` | Owns queue list, active index tracking across moves/deletes, Shuffle/Repeat logic, smooth Quick Duck volume ramp, audio filter state, background prefetch, debounced autosave, and auto-skip. |
| `app/storage.py` | SQLite persistence for playlists, track order, `unavailable` flags, session & audio filter state, hotkeys, theme selection, and window geometry; includes automatic schema migration. |
| `app/models.py` | Lightweight `@dataclass(slots=True)` models (`Track`, `Playlist`, `RepeatMode`) and time formatting. |
| `app/ui/icons.py` | Zero-asset HiDPI `QPainter` vector icon generator (16×16 logical grid, uniform 1.5px stroke, cached with automatic disabled-state dimming). |
| `app/ui/styles.py` | Token-driven dark stylesheet generator (`ThemeTokens` → QSS) + SIL OFL display font loader (`assets/fonts/`) powering all 6 distinct themes (`ASCII Night`, `Deadlocked`, `Retro-Future Amber`, `Retro-Future CRT`, `Cyberpunk Pulse`, `Minimal Flat`). |
| `app/ui/theme_surface.py` | Native Win32 DWM titlebar tinting (`DwmSetWindowAttribute`), `ThemeSurfaceCanvas` (dot-matrix, brushed metal, cyber gradient, noir film grain), `ImmersiveFrame`, `RulerSeekSlider`, and quad-mode `AudioMeterWidget`. |
| `app/ui/player_deck.py` | Self-contained `PlayerDeckWidget` housing the seek ruler, optional recessed OLED readout well, mathematically centered transport controls, audio meter, gaming audio toggles, volume, and tray button. |
| `app/ui/settings_dialog.py` | Compact modal for Gaming Audio settings (`Voice Pocket EQ`, `Loudnorm`, `Quick Duck %`) and click-to-record global hotkey bindings with duplicate clearing and conflict status. |
| `app/ui/queue_widget.py` | `TrackRowDelegate` (zero-child-widget custom row painting with per-theme fonts), `ReorderableListWidget`, `ElidedLabel`, `SeekSlider`. |
| `app/ui/main_window.py` | Main window shell, playlists/queue/search tabs, streamlined iconized system tray integration, working-set memory trimming, and thread-safe UI signal bridges. |
| `build/generate_icon.py` | Generates multi-resolution `assets/icon.ico` (16/32/48/64/256 px) using Qt without Pillow. |
| `build/build_release.py` | Builds standalone PyInstaller `--onedir` bundle, prunes unused Qt DLLs, bundles `mpv.exe`/`deno.exe`, and creates versioned `.zip` + `SHA256SUMS.txt`. |

---

## 4. Key Engineering Decisions (and *Why*)

### 4.1. Overlapped Win32 Named Pipe IPC (`app/mpv_engine.py`)
* **Problem:** Standard blocking file handles (`open(r'\\.\pipe\...', 'r+b')`) on Windows serialize reads and writes on the same handle, causing deadlocks when a reader thread waits for `mpv` events while the UI thread sends `pause` or `seek`.
* **Solution:** Implemented a minimal `WinNamedPipe` wrapper using `ctypes` (`CreateFileW` with `FILE_FLAG_OVERLAPPED`, `ReadFile`, `WriteFile`, `GetOverlappedResult`, `CancelIoEx`). Zero extra packages (`pywin32` not needed), full-duplex, deadlock-free.
* **Memory & CPU guards:**
  * `--no-video --vid=no --audio-display=no` prevents any video decoder or GPU context from initializing.
  * `--demuxer-max-bytes=8MiB --demuxer-max-back-bytes=2MiB` caps `mpv` audio buffering to ~8 minutes of Opus audio, keeping `mpv.exe` around ~40 MB RAM.
  * `time-pos` UI updates are throttled to 4 Hz (reset immediately on explicit `seek` for snappy scrubbing).

### 4.2. Avoiding YouTube HTTP 403 / PO-Token Rejections (`app/yt_service.py`)
* **Problem:** During testing on real YouTube Music tracks, two distinct HTTP 403 causes were identified:
  1. YouTube's `TVHTML5` and `visionos` audio-only DASH streams (`itag=251`/`140`) are increasingly gated behind PO-token checks.
  2. Passing `yt-dlp`'s default browser `http_headers` (specifically `Sec-Fetch-Mode: navigate` and `Accept: text/html`) into `mpv` caused `googlevideo.com` to reject audio requests with `HTTP 403`.
* **Solution:**
  * Prefer `player_client=web_music` with automatic fallback to `web_safari` / `default` (plus a one-shot retry in `QueueManager` if a stream errors).
  * Strip HTML navigation headers before passing stream URLs to `mpv`.
  * Auto-detect any installed/bundled JS runtime (`deno`, `node`, `bun`, `quickjs`) and pass `--js-runtimes` + `--remote-components ejs:github` for YouTube's signature challenges.

### 4.3. Sub-Second Startup via Lazy Imports (`v1.0.1`)
* **Problem:** Top-level imports of `yt_dlp` (`4.55 s`), `ytmusicapi` (`0.70 s`), and `requests` (`0.15 s`) delayed window appearance to `~7.88 s`.
* **Solution:** Deferred all three imports into worker call paths and scheduled a non-blocking `yt.warmup()` 300 ms *after* the window renders. Result: warm `LiteYTM.exe` window appears in **`~0.98 s`** (`984 ms`) with zero feature trade-offs.

### 4.4. System Tray Memory Trimming & Windows EcoQoS (`app/runtime.py`, `app/ui/main_window.py`)
* When the user hides the window to the system tray for gaming, `_hide_to_tray()` runs `trim_process_working_set()` (`gc.collect()` + `SetProcessWorkingSetSize(-1, -1)`) and enables **Windows EcoQoS Efficiency Mode** (`SetProcessInformation(ProcessPowerThrottling)` + `IDLE_PRIORITY_CLASS`) on the UI process only.
* `MpvEngine` explicitly spawns `mpv.exe` with `NORMAL_PRIORITY_CLASS` and EcoQoS disabled so audio playback never inherits UI throttling. Restoring the window immediately returns the UI process to `NORMAL_PRIORITY_CLASS` with EcoQoS off.
* This releases idle Python/Qt pages back to Windows, dropping the UI process working set from ~174 MB to **~31 MB** while `mpv` continues uninterrupted playback at ~40.5 MB.

### 4.5. Non-Blocking Auto-Skip & Persistent Unavailable Tracking
* Playback errors **never** raise modal `QMessageBox` dialogs (which would steal focus and force Alt-Tab out of full-screen games).
* Instead, `QueueManager` logs a concise reason in the non-blocking status badge, persists `unavailable = 1` in SQLite across all playlists containing that `video_id`, and automatically advances to the next playable track (guarded by `_consecutive_failures` so an offline/all-dead queue stops cleanly instead of looping).
* Double-clicking a marked track retries playback and automatically clears the flag if the track becomes playable again.

### 4.6. Updatable `yt-dlp` Outside Frozen `.exe` Builds (`app/updater.py`)
* Because YouTube frequently changes extraction algorithms, baking `yt-dlp` statically into a frozen executable guarantees eventual breakage.
* Clicking the refresh icon downloads the latest official `yt-dlp.exe` from GitHub Releases into `%APPDATA%\LiteYTM\bin\yt-dlp.exe`, verifies its SHA-256 digest against `SHA2-256SUMS`, and swaps it atomically. `YouTubeService` automatically prefers this external binary whenever present.

### 4.7. Standalone Packaging (`--onedir` + Qt Pruning)
* Uses PyInstaller `--onedir` (instead of `--onefile`) to avoid slow per-launch temp-folder decompression and reduce antivirus false positives.
* Uses `PySide6-Essentials` and explicitly excludes + prunes unused transitive Qt libraries (`opengl32sw.dll`, `Qt6Pdf`, `Qt6Quick`, `Qt6Qml`, translations), saving **~45.9 MB** unpacked (~18 MB zipped).

---

## 5. SQLite Schema (`player.db`)

Stored at `%APPDATA%\LiteYTM\player.db` (or `<app_dir>\data\player.db` when `portable.txt` exists).

* `playlists (id, name UNIQUE, created_at, is_system)`
  * Automatic migration adds `is_system` for the pinned `Favorites` playlist (deduplicated by `video_id`, protected from rename/delete).
* `playlist_tracks (id, playlist_id FK CASCADE, position, video_id, title, artist, duration, url, unavailable, unavailable_reason)`
  * Indexed on `(playlist_id, position)`.
  * Automatic `PRAGMA table_info` migration safely adds `unavailable` and `unavailable_reason` to older databases on startup.
* `app_state (key PK, value JSON)`
  * Stores `queue`, `current_index`, `volume`, `shuffle`, `repeat_mode`, `voice_pocket`, `voice_pocket_db`, `loudnorm`, `duck_percent`, `hotkeys`, `theme`, `window_geometry`, and `splitter_sizes`.

---

## 6. Testing & Release Workflow

* **Unit tests** (`tests/`): 19 fast offline tests covering SQLite CRUD/migrations/Favorites/unavailable cleanup, `QueueManager` invariants/auto-skip/audio filters, `SingleInstanceGuard` + clean tray exit, Windows EcoQoS toggling, hotkey parsing/deduplication, all 6 themes & `PlayerDeckWidget` lifecycle, layout persistence, and updater SHA-256 verification.
  ```powershell
  .\.venv\Scripts\python.exe -m unittest discover -s tests -v
  ```
* **CI** (`.github/workflows/ci.yml`): Runs all unit tests on `windows-latest` with `QT_QPA_PLATFORM=offscreen` on every push and PR.
* **Automated Releases** (`.github/workflows/release.yml`): Pushing a `v*` tag runs tests, fetches official `mpv.exe` and `deno.exe`, runs `build/build_release.py`, and publishes `LiteYTM-<tag>-win64.zip` + `SHA256SUMS.txt` to GitHub Releases.

# Changelog

All notable changes to **Lite YTM** are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/).

---

## [1.0.1] - 2026-12-19

### Performance
* **~7.6–8× faster application startup** without removing or weakening any functionality:
  * **Before:** `~7.88 s` from launch to first painted frame (`6.03 s` spent in top-level imports alone).
  * **After:** **`~0.98 s`** (`984 ms`) warm launch on the standalone `LiteYTM.exe` and **`~1.04 s`** from Python source.

### How This Optimization Was Achieved
1. **Lazy-loaded heavy dependencies** (`app/yt_service.py`, `app/updater.py`):
   * Profiling showed `import yt_dlp` alone took `~4.55 s`, `import ytmusicapi` took `~0.70 s`, and `import requests` took `~0.15 s` synchronously before the window could be created.
   * Moved `yt_dlp`, `ytmusicapi`, and `requests` imports out of module top-level into the background worker methods that actually use them.
   * If a user updates `yt-dlp` to the external `yt-dlp.exe` binary, the built-in Python `yt_dlp` module is never imported into the UI process at all.
2. **Deferred `PATH` probing & post-show warmup** (`app/yt_service.py`, `app/ui/main_window.py`):
   * Moved JS-runtime discovery (`shutil.which` for `deno` / `node` / `bun` / `quickjs`) out of `YouTubeService.__init__` into a lazy check.
   * Added a gentle background warmup (`QTimer.singleShot(300, ...)` → `yt.warmup()`) that initializes `ytmusicapi` and JS-runtime detection *after* the window is already visible on screen.
3. **Removed redundant startup work** (`main.py`, `app/ui/main_window.py`):
   * Removed duplicate stylesheet compilation in `main.py` (the active theme stylesheet is applied once inside `MainWindow`).
   * Removed synchronous `yt-dlp` version lookup during initial UI widget construction.
4. **Frozen-bundle safety** (`build/build_release.py`):
   * Added explicit `--hidden-import` flags for `yt_dlp`, `ytmusicapi`, and `requests` so PyInstaller reliably bundles all lazy-imported modules.

### Documentation
* Added `CHANGELOG.md` and `docs/ARCHITECTURE.md` documenting system design, key engineering trade-offs, benchmarks, and database schema.

---

## [1.0.0] - 2026-12-18

### Added
* **Headless audio-only playback engine** (`app/mpv_engine.py`): controls `mpv --no-video --vid=no` over full-duplex Win32 Overlapped Named Pipe IPC with an 8 MiB demuxer cap (~40 MB RAM, 0% GPU).
* **YouTube Music & YouTube integration** (`app/yt_service.py`): fast search via `ytmusicapi`, direct track & playlist URL extraction, `web_music` client priority with safe fallback to avoid YouTube PO-token HTTP 403 errors, 25-minute bounded stream URL cache, and automatic JS-runtime discovery (`deno`, `node`, `bun`, `quickjs`).
* **Smart Queue & Prefetch** (`app/queue_manager.py`): Drag & Drop reordering, Play Next, Shuffle, Repeat (`Off` / `All` / `One`), background next-track URL prefetching, debounced session autosave, and non-blocking automatic skipping of unavailable videos (with infinite-loop protection).
* **Local Playlists & Persistence** (`app/storage.py`): SQLite database stored in `%APPDATA%\LiteYTM\player.db` (or `./data/` with `portable.txt`), automatic schema migration, playlist CRUD, YouTube playlist URL import, and persistent `Unavailable` marking with 1-click cleanup.
* **System Tray Gaming Mode & Memory Trim** (`app/ui/main_window.py`): closing or minimizing hides the window to system tray, pauses all UI updates (`0% GPU`), and trims unused Windows working-set memory (`~72 MB` total RAM across UI + `mpv`).
* **Global Media & Gaming Hotkeys** (`app/hotkeys.py`): zero-polling Win32 `RegisterHotKey` support for hardware media keys plus `Ctrl+Alt+Space/Arrows` fallback shortcuts without Alt-Tab.
* **1-Click `yt-dlp` Engine Updater** (`app/updater.py`): downloads official `yt-dlp.exe` from GitHub Releases into `%APPDATA%\LiteYTM\bin\` with SHA-256 verification against `SHA2-256SUMS`.
* **Minimalist / Cyberpunk UI & Custom Vector Icons** (`app/ui/styles.py`, `app/ui/icons.py`, `app/ui/queue_widget.py`): 4 switchable themes (`ASCII Night`, `FlowCore Neon`, `FlowCore Cyber`, `FlowCore Amber`), custom 1.5px HiDPI vector icons, `TrackRowDelegate`, `ElidedLabel`, and window layout persistence.
* **Production Hygiene & CI/CD**: Single-instance guard (`QLocalServer`), rotating file logging (`app.log`) + crash dialog, PyInstaller `--onedir` portable bundler with unused Qt DLL pruning (~45.9 MB saved), 12 unit tests, and GitHub Actions CI + tag-based Release workflows.

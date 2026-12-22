# Changelog

All notable changes to **Lite YTM** are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/).

---

## [1.2.1] - 2026-12-22

### Added
* **`Deadlocked` Occult Noir Theme** (`app/ui/styles.py`, `app/ui/theme_surface.py`, `app/ui/main_window.py`, `assets/fonts/`):
  * Warm espresso-charcoal noir surfaces with subtle vintage film grain, airy borderless inner lists, soft `8px` cards, whisper-soft antique brass hairlines, and a miniature Art Deco 8-point compass emblem in the header.
  * **Spirit Violet (`#9D7BE0`) + Antique Brass (`#E6BC65`)** dual-tone accents, circular `40×40` Play/Pause medallion (and circular tray/window icon), Spirit-to-Brass seek bar with circular brass bead handle, and floating borderless Deco audio bars.
  * Bundled open-source **`Yeseva One`** display font (SIL OFL 1.1, Latin + Cyrillic, ~105 KB) for brand, headings, tabs, and Now Playing titles while keeping track lists in smooth `Segoe UI` for zero eye strain. Automatically bundled by `build/build_release.py`.

---

## [1.2.0] - 2026-12-22

### Added
* **Favorites (Liked Songs)** (`app/storage.py`, `app/ui/player_deck.py`, `app/ui/main_window.py`, `app/ui/icons.py`, `app/hotkeys.py`):
  * Pinned system **`Favorites`** playlist always at the top of the sidebar (protected against accidental rename/delete, automatic `video_id` deduplication, newest liked tracks placed at the top).
  * 1-click **heart toggle** right on the bottom player deck beside the current track (Play/Pause stays `+0.0 px` centered across all themes).
  * Customizable global hotkey **`Ctrl+Alt+L`** (`Favorite current track`) to save great tracks straight from full-screen games without Alt-Tab, plus quick **Add / Remove from Favorites** in Search, Queue, Playlist, and System Tray menus.
  * Automatic SQLite migration adds `is_system` to existing `playlists` tables safely (and adopts any pre-existing `"Favorites"` playlist).
* **Windows EcoQoS Efficiency Mode in System Tray** (`app/runtime.py`, `app/mpv_engine.py`, `app/ui/main_window.py`):
  * When minimized/hidden to the system tray, the Python UI process now enables Win32 `PROCESS_POWER_THROTTLING_EXECUTION_SPEED` (Windows EcoQoS / Efficiency Mode) + `IDLE_PRIORITY_CLASS` alongside working-set trimming, yielding CPU cores cleanly to games.
  * Automatically restores `NORMAL_PRIORITY_CLASS` and disables EcoQoS the instant the window is reopened.
  * `MpvEngine` explicitly launches `mpv.exe` at `NORMAL_PRIORITY_CLASS` with EcoQoS disabled so audio decoding never inherits UI throttling or stutters.
* Expanded offline unit test suite from 17 to **19 tests**.

---

## [1.1.0] - 2026-12-19

### Added
* **Gaming Audio Suite** (`app/mpv_engine.py`, `app/queue_manager.py`, `app/ui/settings_dialog.py`):
  * **Quick Duck (Focus Mode):** Smooth 200 ms relative volume ramp (`5–50%` of current volume) for instant teammate/voice-chat clarity during matches without muting or losing track position.
  * **Voice Pocket EQ:** Zero-CPU-bloat `mpv` `lavfi` parametric dip at `2.2 kHz` (`-3` / `-5` / `-7 dB`) that carves acoustic space for human speech without making music sound muffled.
  * **Volume Normalization (`dynaudnorm`):** Optional dynamic loudness leveling across loud/quiet YouTube uploads.
  * **Mute toggle & deck quick controls:** Dedicated one-click toggles for Voice Pocket EQ, Quick Duck, and Mute right on the bottom player deck and in the system tray menu.
* **Audio & Hotkey Settings Dialog** (`app/ui/settings_dialog.py`, `app/hotkeys.py`):
  * All 8 custom global hotkeys (`Play/Pause`, `Next`, `Previous`, `Volume Up/Down`, `Mute`, `Quick Duck`, `Voice Pocket EQ`) are now rebindable via click-to-record capture, persisted in SQLite, with automatic duplicate clearing and Win32 conflict indicators. Hardware media keys remain always active.
* **5 Visually Distinct Themes + Native Windows Dark Titlebar** (`app/ui/styles.py`, `app/ui/theme_surface.py`):
  * Native Win10/11 titlebar and border tinting via Win32 `DwmSetWindowAttribute` matching the active theme.
  * **`ASCII Night`:** Eye-friendly hybrid typography (`Segoe UI` track lists + `Consolas` TUI tabs/headers/metrics), sharp `0px` hairline frames with ASCII corner brackets (`┌ ┐ └ ┘`), soft night dot-matrix backdrop, `>>` active cursor, seek ruler, and moonlit-window empty-state art.
  * **`Retro-Future Amber` & `Retro-Future CRT`:** Industrial `Bahnschrift` (DIN 1451) + `Lucida Console` typography, brushed gunmetal chassis, slotted corner screws, cooling vent grooves, 3D beveled keycaps, recessed smoked-glass OLED display well, calibrated fader ruler, and 8-segment LED VU meter.
  * **`Cyberpunk Pulse`:** `Bahnschrift SemiCondensed`, true 45° chamfered cut-corner HUD frames, midnight-blue → violet → magenta gradient backdrop/borders/controls, and an 8-bar neon spectrum meter with peak caps. (Legacy `flowcore_*` keys migrate automatically.)
  * **`Minimal (Flat)`:** Zero-texture `Segoe UI` dark theme for pure Alt-Tab clarity.
  * All themes remain **0% GPU in system tray** (~0.05 MB cached procedural tiles).
* **Streamlined Iconized System Tray Menu** (`app/ui/main_window.py`):
  * Focused exclusively on in-game controls (`Open`, `Play/Pause`, `Previous`, `Next`, `Quick Duck`, `Voice Pocket EQ`, `Mute`, `Quit`) with theme-tinted vector icons and live active indicators.

### Changed
* **Modular UI Refactor:** Extracted bottom playback controls into `app/ui/player_deck.py` (`PlayerDeckWidget`) and procedural surfaces/DWM framing/VU meters into `app/ui/theme_surface.py`, shrinking `MainWindow` by ~200 lines and ensuring exact horizontal centering (`+0.0 px`) of Play/Pause across all themes.
* **Polished Disabled Icons:** `app/ui/icons.py` now generates dimmed `QIcon.Mode.Disabled` pixmaps automatically for clear visual hierarchy.

### Fixed
* **Clean Process Exit from System Tray (`main.py`, `app/ui/main_window.py`):** Previously, clicking **Quit** in the tray menu closed SQLite and the window while `setQuitOnLastWindowClosed(False)` kept the Qt event loop and `SingleInstanceGuard` socket alive, causing a subsequent launch to wake the closed window with `Cannot operate on a closed database`. `MainWindow` now emits `exited` on cleanup to release `SingleInstanceGuard` and call `app.quit()`, and blocks resurrection after cleanup.
* Expanded offline unit test suite from 12 to **17 tests**.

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

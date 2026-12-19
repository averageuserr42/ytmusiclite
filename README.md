# Lite YTM

A lightweight, native Windows audio player for **YouTube** and **YouTube Music**, built to run silently in the background while gaming — **~72 MB RAM, <1% CPU, and 0% GPU in system tray**.

No Electron. No Chromium. No video decoding. Just clean audio via headless `mpv` + `yt-dlp`.

![Lite YTM — ASCII Night Theme](assets/screenshots/ascii-night.png)

---

## Why Lite YTM?

| Player | RAM (Background / Gaming) | GPU Usage | Native Queue & Playlists |
| :--- | :---: | :---: | :---: |
| Chrome / Edge (YouTube Music tab) | 500–1,200+ MB | Active (video/DOM) | Browser tab |
| Electron Desktop Wrappers | 250–500 MB | Active (Chromium) | Yes |
| **Lite YTM (in system tray)** | **~72 MB** (`~31 MB` UI + `~40 MB` `mpv`) | **0%** | **Yes (SQLite + Drag & Drop)** |

---

## Features

* **Audio-only playback (`mpv --no-video --vid=no`):** Direct audio playback through Windows WASAPI with capped memory buffering and zero video decoding.
* **YouTube Music & YouTube search + direct links:** Search tracks/videos or paste any YouTube / YouTube Music song or playlist URL.
* **Smart Queue:** Drag & Drop reordering, Play Next, Shuffle, Repeat (`Off` / `All` / `One`), background prefetch of the next track, and debounced autosave across restarts.
* **Auto-skip unavailable videos:** Dead, private, or region-blocked tracks are automatically skipped without blocking popups, marked as `Unavailable` across your queue and saved playlists, and removable in one click.
* **Local Playlists (SQLite):** Create, rename, reorder, save your current queue as a playlist, or import YouTube playlists by URL.
* **System Tray Gaming Mode:** Closing or minimizing hides the window completely, trims unused Windows working-set memory, and pauses all UI painting (`0% GPU`).
* **Global Media & Gaming Hotkeys:** Control playback from inside full-screen games without Alt-Tab (native Win32 `RegisterHotKey`, zero polling overhead).
* **1-Click `yt-dlp` Engine Update:** Update `yt-dlp.exe` directly from GitHub Releases (SHA-256 verified) right from the header or tray menu whenever YouTube changes its backend.
* **4 Built-in Minimalist / Cyberpunk Themes:** `ASCII Night` (default), `FlowCore Neon`, `FlowCore Cyber`, and `FlowCore Amber` — with custom 1.5px HiDPI vector icons.

<details>
<summary>More theme previews (FlowCore Neon & FlowCore Cyber)</summary>

![FlowCore Neon](assets/screenshots/flowcore-neon.png)
![FlowCore Cyber](assets/screenshots/flowcore-cyber.png)

</details>

---

## Global Hotkeys (No Alt-Tab Required)

| Shortcut | Action |
| :--- | :--- |
| `Media Play/Pause` or `Ctrl + Alt + Space` | Play / Pause |
| `Media Next` or `Ctrl + Alt + →` | Next track |
| `Media Previous` or `Ctrl + Alt + ←` | Previous track |
| `Ctrl + Alt + ↑` / `Ctrl + Alt + ↓` | Volume +5% / -5% |
| `Space` / `←` / `→` *(window focused)* | Play/Pause · Seek ±5s |

---

## Download & Run (Windows x64)

1. Download the latest **`LiteYTM-vX.X.X-win64.zip`** from [**Releases**](../../releases/latest).
2. Extract the folder anywhere (e.g. `C:\Apps\LiteYTM`) and run **`LiteYTM.exe`**.
   * `mpv.exe` and `deno.exe` are bundled inside `bin/` — no Python, Node.js, or external dependencies required.
   * Playlists, settings, and logs are stored in `%APPDATA%\LiteYTM\`.
   * **Portable mode:** create an empty `portable.txt` file next to `LiteYTM.exe` to keep all data inside `./data/`.

---

## Run from Source / Development

Requirements: Python 3.12+, `mpv`, and a JS runtime (`deno` or `node`) for `yt-dlp`.

```powershell
# Install mpv (if not installed)
winget install --id shinchiro.mpv --exact

# Create venv and install lightweight dependencies (no WebEngine)
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt

# Launch
.\.venv\Scripts\python.exe main.py
```

### Run Unit Tests
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### Build Standalone Windows Bundle Locally
```powershell
.\.venv\Scripts\pip.exe install pyinstaller
.\.venv\Scripts\python.exe build\build_release.py --version 1.0.0
```
Outputs `dist/LiteYTM/LiteYTM.exe`, `dist/LiteYTM-v1.0.0-win64.zip`, and `dist/SHA256SUMS.txt`.

---

## Documentation & Changelog

* [**Architecture & Engineering Notes**](docs/ARCHITECTURE.md) — module map, IPC & HTTP 403 decisions, startup optimization breakdown, SQLite schema, and build pipeline.
* [**Changelog**](CHANGELOG.md) — version history and measured improvements.

---

## Credits & License

Built with [PySide6](https://doc.qt.io/qtforpython-6/), [mpv](https://mpv.io/), [yt-dlp](https://github.com/yt-dlp/yt-dlp), and [ytmusicapi](https://github.com/sigma67/ytmusicapi).
Released under the [MIT License](LICENSE).

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from app.models import Track
from app.runtime import get_app_dir
from app.updater import find_external_ytdlp


logger = logging.getLogger(__name__)


_YT_URL_RE = re.compile(
    r"^(https?://)?(www\.|m\.|music\.)?(youtube\.com|youtu\.be)/",
    re.IGNORECASE,
)


class _SilentLogger:
    def debug(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        pass

    def error(self, msg: str) -> None:
        pass


@dataclass(slots=True)
class ResolvedStream:
    url: str
    http_headers: dict[str, str]
    resolved_at: float
    duration: int = 0
    title: str = ""
    artist: str = ""


class YouTubeService:
    """Handles fast YouTube Music search, URL/playlist extraction, and direct audio stream resolution."""

    CACHE_TTL_SECONDS = 25 * 60  # 25 minutes (YT URLs typically live ~6 hours)

    def __init__(self, data_dir: Path | None = None) -> None:
        self._data_dir = data_dir
        self._ytm_lock = threading.Lock()
        self._ytm: Any = None
        self._cache_lock = threading.Lock()
        self._stream_cache: dict[str, ResolvedStream] = {}
        self._js_runtime_checked = False
        self._js_runtime: tuple[str, str] | None = None

    def _get_js_runtime(self) -> tuple[str, str] | None:
        if not self._js_runtime_checked:
            self._js_runtime = self._detect_js_runtime()
            self._js_runtime_checked = True
        return self._js_runtime

    def warmup(self) -> None:
        """Gently pre-warms JS runtime detection and ytmusicapi in a background thread after UI shows."""
        self._get_js_runtime()
        try:
            self._get_ytm()
        except Exception:
            pass

    @staticmethod
    def _detect_js_runtime() -> tuple[str, str] | None:
        """Finds an available JS runtime (bundled or system) for yt-dlp's YouTube JS challenges."""
        bin_dir = get_app_dir() / "bin"
        candidates: list[tuple[str, str | None]] = [
            ("deno", str(bin_dir / "deno.exe") if (bin_dir / "deno.exe").is_file() else None),
            ("deno", shutil.which("deno")),
            ("node", str(bin_dir / "node.exe") if (bin_dir / "node.exe").is_file() else None),
            ("node", shutil.which("node")),
            (
                "node",
                r"C:\Program Files\nodejs\node.exe"
                if os.path.isfile(r"C:\Program Files\nodejs\node.exe")
                else None,
            ),
            ("bun", shutil.which("bun")),
            ("quickjs", shutil.which("qjs") or shutil.which("quickjs")),
        ]
        for runtime_name, path in candidates:
            if path and os.path.isfile(path):
                logger.info("Using JS runtime for yt-dlp: %s (%s)", runtime_name, path)
                return runtime_name, path
        logger.warning("No JS runtime (deno/node/bun/quickjs) found; some YouTube tracks may fail")
        return None

    def _base_ydl_opts(self) -> dict[str, Any]:
        opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "logger": _SilentLogger(),
            "skip_download": True,
        }
        js_rt = self._get_js_runtime()
        if js_rt:
            rt_name, rt_path = js_rt
            opts["js_runtimes"] = {rt_name: {"path": rt_path}}
            opts["remote_components"] = ["ejs:github"]
        return opts

    def _run_ytdlp_extract(
        self,
        url: str,
        *,
        fmt: str | None = None,
        clients: list[str] | None = None,
        flat_playlist: bool = False,
        no_playlist: bool = True,
        ignore_errors: bool = False,
    ) -> dict[str, Any] | None:
        """
        Extracts info JSON via user-updated external yt-dlp.exe if installed,
        otherwise falls back to the built-in yt_dlp Python library (lazy-imported).
        """
        js_rt = self._get_js_runtime()
        ext_bin = find_external_ytdlp(self._data_dir)
        if ext_bin is not None:
            cmd = [str(ext_bin), "--dump-single-json", "--no-warnings", "--quiet", "--skip-download"]
            if fmt:
                cmd += ["-f", fmt]
            if clients:
                cmd += ["--extractor-args", f"youtube:player_client={','.join(clients)}"]
            if flat_playlist:
                cmd.append("--flat-playlist")
            if no_playlist:
                cmd.append("--no-playlist")
            if ignore_errors:
                cmd.append("--ignore-errors")
            if js_rt:
                rt_name, rt_path = js_rt
                cmd += ["--js-runtimes", f"{rt_name}:{rt_path}", "--remote-components", "ejs:github"]
            cmd.append(url)

            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=35,
                creationflags=flags,
            )
            if proc.returncode != 0 and not proc.stdout.strip():
                err_txt = proc.stderr.strip() or f"yt-dlp exited with code {proc.returncode}"
                raise RuntimeError(err_txt)
            stdout = proc.stdout.strip()
            if not stdout:
                return None
            return json.loads(stdout)

        import yt_dlp

        opts: dict[str, Any] = {
            **self._base_ydl_opts(),
            "noplaylist": no_playlist,
            "ignoreerrors": ignore_errors,
        }
        if fmt:
            opts["format"] = fmt
        if flat_playlist:
            opts["extract_flat"] = "in_playlist"
        if clients:
            opts["extractor_args"] = {"youtube": {"player_client": clients}}

        with yt_dlp.YoutubeDL(opts) as ydl:
            return ydl.extract_info(url, download=False)

    def _get_ytm(self) -> Any:
        with self._ytm_lock:
            if self._ytm is None:
                from ytmusicapi import YTMusic

                self._ytm = YTMusic()
            return self._ytm

    @staticmethod
    def is_url(text: str) -> bool:
        stripped = text.strip()
        return bool(_YT_URL_RE.match(stripped)) or stripped.startswith(("http://", "https://"))

    @staticmethod
    def is_playlist_url(url: str) -> bool:
        parsed = urlparse(url.strip())
        qs = parse_qs(parsed.query)
        if "/playlist" in parsed.path.lower() and "list" in qs:
            return True
        if "list" in qs and "v" not in qs:
            return True
        return False

    # ── Search ─────────────────────────────────────────────────────────────

    def search(self, query: str, mode: str = "songs", limit: int = 20) -> list[Track]:
        """Search YouTube Music (mode='songs' or 'videos')."""
        clean = query.strip()
        if not clean:
            return []

        ytm = self._get_ytm()
        ytm_filter = "songs" if mode == "songs" else "videos"
        results = ytm.search(clean, filter=ytm_filter, limit=limit)
        tracks: list[Track] = []
        seen: set[str] = set()

        for item in results:
            video_id = item.get("videoId")
            if not video_id or video_id in seen:
                continue
            seen.add(video_id)

            title = str(item.get("title") or "Untitled")
            artists_raw = item.get("artists") or []
            artist_names = [a.get("name", "") for a in artists_raw if isinstance(a, dict) and a.get("name")]
            artist = ", ".join(artist_names) if artist_names else "YouTube"

            duration = int(item.get("duration_seconds") or 0)
            if duration <= 0 and item.get("duration"):
                duration = _parse_duration_str(str(item["duration"]))

            tracks.append(
                Track(
                    video_id=video_id,
                    title=title,
                    artist=artist,
                    duration=duration,
                    url=f"https://www.youtube.com/watch?v={video_id}",
                )
            )
        return tracks

    # ── URL & Playlist Metadata Extraction ─────────────────────────────────

    def extract_from_url(self, url: str, allow_playlist: bool | None = None) -> tuple[str | None, list[Track]]:
        """
        Extracts track(s) metadata from a YouTube / YouTube Music URL.
        Returns (playlist_title_or_None, list_of_tracks).
        """
        clean_url = url.strip()
        if not clean_url.startswith(("http://", "https://")):
            clean_url = "https://" + clean_url

        want_playlist = self.is_playlist_url(clean_url) if allow_playlist is None else allow_playlist

        info = self._run_ytdlp_extract(
            clean_url,
            flat_playlist=want_playlist,
            no_playlist=not want_playlist,
            ignore_errors=True,
        )

        if not info:
            return None, []

        if "entries" in info and info["entries"] is not None:
            playlist_title = str(info.get("title") or "YouTube Playlist")
            tracks: list[Track] = []
            for entry in info["entries"]:
                if not entry:
                    continue
                track = self._entry_to_track(entry)
                if track:
                    tracks.append(track)
            return playlist_title, tracks

        track = self._entry_to_track(info)
        return None, ([track] if track else [])

    @staticmethod
    def _entry_to_track(entry: dict[str, Any]) -> Track | None:
        video_id = str(entry.get("id") or "")
        url = str(entry.get("webpage_url") or entry.get("url") or "")
        if not video_id and url:
            video_id = _extract_video_id(url)
        if not url and video_id:
            url = f"https://www.youtube.com/watch?v={video_id}"
        if not url:
            return None

        title = str(entry.get("title") or "Untitled")
        if title in ("[Deleted video]", "[Private video]"):
            return None

        artist = str(
            entry.get("artist")
            or entry.get("creator")
            or entry.get("uploader")
            or entry.get("channel")
            or "YouTube"
        )
        duration = int(entry.get("duration") or 0)
        return Track(
            video_id=video_id or url,
            title=title,
            artist=artist,
            duration=duration,
            url=url,
        )

    # ── Audio Stream Resolution (with TTL Cache) ───────────────────────────

    def get_cached_stream(self, track: Track) -> ResolvedStream | None:
        key = track.video_id or track.url
        with self._cache_lock:
            cached = self._stream_cache.get(key)
            if cached and (time.monotonic() - cached.resolved_at) < self.CACHE_TTL_SECONDS:
                return cached
        return None

    def invalidate_cache(self, track: Track) -> None:
        key = track.video_id or track.url
        with self._cache_lock:
            self._stream_cache.pop(key, None)

    def clear_cache(self) -> None:
        with self._cache_lock:
            self._stream_cache.clear()

    def resolve_stream(
        self,
        track: Track,
        force_refresh: bool = False,
        fallback_mode: bool = False,
    ) -> ResolvedStream:
        """Resolves a direct playable stream URL via yt-dlp without PO-token 403 blocks."""
        if not force_refresh:
            cached = self.get_cached_stream(track)
            if cached is not None:
                return cached

        target_url = track.url or f"https://www.youtube.com/watch?v={track.video_id}"

        # web_music avoids YouTube's PO-token HTTP 403 on music tracks;
        # fallback_mode tries web_safari / default clients (e.g., for live streams or edge cases).
        client_attempts: list[tuple[list[str], str]] = (
            [
                (["web_safari", "web_music"], "bestaudio[acodec=opus]/bestaudio/18/best"),
                (["default"], "bestaudio[ext=m4a]/bestaudio/best"),
            ]
            if fallback_mode
            else [
                (["web_music"], "bestaudio[acodec=opus]/bestaudio/18/best"),
                (["web_safari", "default"], "bestaudio/18/best"),
            ]
        )

        info: dict[str, Any] | None = None
        last_err: Exception | None = None
        for clients, fmt in client_attempts:
            try:
                info = self._run_ytdlp_extract(
                    target_url,
                    fmt=fmt,
                    clients=clients,
                    no_playlist=True,
                )
                if info and (info.get("url") or info.get("formats") or info.get("requested_formats")):
                    break
            except Exception as exc:
                last_err = exc
                info = None

        if not info:
            raise RuntimeError(f"Couldn't load audio stream: {last_err or 'empty response'}")

        stream_url = info.get("url")
        if not stream_url:
            formats = info.get("requested_formats") or info.get("formats") or []
            audio_only = [
                f for f in formats
                if f.get("url") and f.get("acodec") not in (None, "none") and f.get("vcodec") in (None, "none")
            ]
            chosen = audio_only[-1] if audio_only else (formats[-1] if formats else None)
            if chosen and chosen.get("url"):
                stream_url = chosen["url"]

        if not stream_url:
            raise RuntimeError("No direct audio stream returned by YouTube")

        # Do NOT pass yt-dlp's HTML navigation headers (Sec-Fetch-Mode: navigate, Accept: text/html),
        # as googlevideo.com rejects stream requests carrying them with HTTP 403.
        resolved = ResolvedStream(
            url=str(stream_url),
            http_headers={},
            resolved_at=time.monotonic(),
            duration=int(info.get("duration") or track.duration or 0),
            title=str(info.get("title") or track.title),
            artist=str(info.get("artist") or info.get("uploader") or track.artist),
        )

        key = track.video_id or track.url
        with self._cache_lock:
            # Keep cache bounded so RAM never grows over long sessions
            if len(self._stream_cache) > 64:
                oldest_key = min(self._stream_cache, key=lambda k: self._stream_cache[k].resolved_at)
                self._stream_cache.pop(oldest_key, None)
            self._stream_cache[key] = resolved

        return resolved


def _parse_duration_str(text: str) -> int:
    parts = [p for p in text.strip().split(":") if p.isdigit()]
    if not parts:
        return 0
    total = 0
    for p in parts:
        total = total * 60 + int(p)
    return total


def _extract_video_id(url: str) -> str:
    parsed = urlparse(url)
    if "youtu.be" in parsed.netloc.lower():
        return parsed.path.strip("/").split("/")[0]
    qs = parse_qs(parsed.query)
    if "v" in qs and qs["v"]:
        return qs["v"][0]
    return ""

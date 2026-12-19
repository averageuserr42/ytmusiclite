from __future__ import annotations

import hashlib
import logging
import os
import subprocess
from pathlib import Path

from app.runtime import get_app_dir, get_data_dir


logger = logging.getLogger(__name__)

_RELEASE_API_URL = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
_USER_AGENT = "LiteYTM-Updater/1.0"


def get_managed_ytdlp_path(data_dir: Path | None = None) -> Path:
    base = data_dir if data_dir is not None else get_data_dir()
    return base / "bin" / "yt-dlp.exe"


def find_external_ytdlp(data_dir: Path | None = None) -> Path | None:
    """Returns the user-updated or bundled yt-dlp.exe if available, else None."""
    managed = get_managed_ytdlp_path(data_dir)
    if managed.is_file():
        return managed
    bundled = get_app_dir() / "bin" / "yt-dlp.exe"
    if bundled.is_file():
        return bundled
    return None


def get_ytdlp_version(data_dir: Path | None = None) -> str:
    ext = find_external_ytdlp(data_dir)
    if ext is not None:
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                [str(ext), "--version"],
                capture_output=True,
                text=True,
                timeout=8,
                creationflags=flags,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip()
        except Exception as exc:
            logger.warning("Failed to query external yt-dlp version: %s", exc)
    try:
        import yt_dlp.version

        return f"{yt_dlp.version.__version__} (built-in)"
    except Exception:
        return "unknown"


def parse_sha256sums(text: str, filename: str = "yt-dlp.exe") -> str | None:
    """Extracts the SHA-256 hex digest for `filename` from yt-dlp's SHA2-256SUMS file."""
    target = filename.lower()
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2:
            digest = parts[0].strip().lower()
            fname = parts[-1].lstrip("*").strip().lower()
            if fname == target and len(digest) == 64:
                return digest
    return None


def update_ytdlp_binary(data_dir: Path | None = None, timeout: int = 30) -> tuple[str, bool, Path]:
    """
    Downloads the latest official yt-dlp.exe from GitHub Releases into <data_dir>/bin/yt-dlp.exe,
    verifying its SHA-256 checksum against SHA2-256SUMS before atomically replacing the binary.

    Returns (version_tag, was_updated, binary_path).
    """
    import requests

    headers = {"User-Agent": _USER_AGENT, "Accept": "application/vnd.github+json"}
    resp = requests.get(_RELEASE_API_URL, headers=headers, timeout=timeout)
    resp.raise_for_status()
    release = resp.json()

    tag = str(release.get("tag_name") or "").strip()
    assets = release.get("assets") or []

    exe_url = ""
    sums_url = ""
    for asset in assets:
        name = str(asset.get("name") or "")
        dl_url = str(asset.get("browser_download_url") or "")
        if name == "yt-dlp.exe":
            exe_url = dl_url
        elif name == "SHA2-256SUMS":
            sums_url = dl_url

    if not exe_url:
        raise RuntimeError("yt-dlp.exe asset not found in latest GitHub release")

    target_path = get_managed_ytdlp_path(data_dir)
    if target_path.is_file() and tag:
        current = get_ytdlp_version(data_dir)
        if current == tag:
            return tag, False, target_path

    expected_sha: str | None = None
    if sums_url:
        sums_resp = requests.get(sums_url, headers={"User-Agent": _USER_AGENT}, timeout=timeout)
        sums_resp.raise_for_status()
        expected_sha = parse_sha256sums(sums_resp.text, "yt-dlp.exe")

    if not expected_sha:
        raise RuntimeError("Could not find SHA-256 checksum for yt-dlp.exe")

    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_suffix(".exe.tmp")
    hasher = hashlib.sha256()

    try:
        with requests.get(exe_url, headers={"User-Agent": _USER_AGENT}, stream=True, timeout=timeout) as dl:
            dl.raise_for_status()
            with open(tmp_path, "wb") as f:
                for chunk in dl.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)
                        hasher.update(chunk)

        actual_sha = hasher.hexdigest().lower()
        if actual_sha != expected_sha:
            raise RuntimeError(f"Checksum mismatch for yt-dlp.exe (got {actual_sha[:12]}…)")

        os.replace(tmp_path, target_path)
        logger.info("Updated external yt-dlp.exe to %s at %s", tag, target_path)
        return tag or get_ytdlp_version(data_dir), True, target_path
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise

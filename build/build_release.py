from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.mpv_engine import find_mpv_executable
from app.runtime import APP_VERSION
from build.generate_icon import generate_ico


# Explicitly exclude heavy unused Qt/stdlib modules so the release stays lean.
_EXCLUDED_MODULES = [
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebChannel",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQuickControls2",
    "PySide6.QtQml",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtSql",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "PySide6.QtTest",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtLocation",
    "PySide6.QtRemoteObjects",
    "PySide6.QtScxml",
    "PySide6.QtStateMachine",
    "PySide6.QtTextToSpeech",
    "PySide6.QtWebSockets",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "tkinter",
    "unittest",
    "pytest",
]


# Unused Qt DLLs/plugins sometimes pulled transitively by PySide6 hooks
_PRUNE_PATTERNS = [
    "opengl32sw.dll",
    "d3dcompiler_47.dll",
    "Qt6Pdf*.dll",
    "Qt6Quick*.dll",
    "Qt6Qml*.dll",
    "Qt6VirtualKeyboard*.dll",
    "Qt6OpenGL*.dll",
    "Qt6ShaderTools*.dll",
    "qpdf.dll",
]


def _prune_unused_qt_files(app_out: Path) -> None:
    internal = app_out / "_internal"
    if not internal.is_dir():
        return
    saved_bytes = 0
    for pattern in _PRUNE_PATTERNS:
        for f in internal.rglob(pattern):
            if f.is_file():
                saved_bytes += f.stat().st_size
                f.unlink()
    translations = internal / "PySide6" / "translations"
    if translations.is_dir():
        saved_bytes += sum(p.stat().st_size for p in translations.rglob("*") if p.is_file())
        shutil.rmtree(translations, ignore_errors=True)
    if saved_bytes:
        print(f"Pruned {saved_bytes / (1024 * 1024):.1f} MB of unused Qt files")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_release(
    version: str,
    mpv_path: str | None = None,
    deno_path: str | None = None,
    ytdlp_path: str | None = None,
    skip_zip: bool = False,
) -> Path:
    icon_path = generate_ico(ROOT / "assets" / "icon.ico")
    dist_root = ROOT / "dist"
    work_root = ROOT / "build" / "pyinstaller_work"
    app_out = dist_root / "LiteYTM"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name",
        "LiteYTM",
        "--icon",
        str(icon_path),
        "--distpath",
        str(dist_root),
        "--workpath",
        str(work_root),
        "--specpath",
        str(work_root),
        # ytmusicapi reads locale JSON files from its package data;
        # keep lazy-imported modules explicitly bundled.
        "--collect-data",
        "ytmusicapi",
        "--hidden-import",
        "yt_dlp",
        "--hidden-import",
        "ytmusicapi",
        "--hidden-import",
        "requests",
    ]
    for mod in _EXCLUDED_MODULES:
        cmd.extend(["--exclude-module", mod])
    cmd.append(str(ROOT / "main.py"))

    print("Running PyInstaller...")
    subprocess.run(cmd, cwd=str(ROOT), check=True)
    _prune_unused_qt_files(app_out)

    # Bundle external media binaries into dist/LiteYTM/bin/
    bin_dir = app_out / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)

    resolved_mpv = mpv_path or find_mpv_executable()
    if resolved_mpv and Path(resolved_mpv).is_file():
        shutil.copy2(resolved_mpv, bin_dir / "mpv.exe")
        print(f"Bundled mpv.exe from {resolved_mpv}")
    else:
        print("WARNING: mpv.exe not found; bundle will expect mpv installed on PATH.")

    if deno_path and Path(deno_path).is_file():
        shutil.copy2(deno_path, bin_dir / "deno.exe")
        print(f"Bundled deno.exe from {deno_path}")

    if ytdlp_path and Path(ytdlp_path).is_file():
        shutil.copy2(ytdlp_path, bin_dir / "yt-dlp.exe")
        print(f"Bundled yt-dlp.exe from {ytdlp_path}")

    fonts_src = ROOT / "assets" / "fonts"
    if fonts_src.is_dir():
        shutil.copytree(fonts_src, app_out / "assets" / "fonts", dirs_exist_ok=True)
        print(f"Bundled fonts from {fonts_src}")

    for doc_name in ("README.md", "LICENSE"):
        src = ROOT / doc_name
        if src.is_file():
            shutil.copy2(src, app_out / doc_name)

    total_mb = sum(p.stat().st_size for p in app_out.rglob("*") if p.is_file()) / (1024 * 1024)
    print(f"Unpacked bundle size: {total_mb:.1f} MB ({app_out})")

    if skip_zip:
        return app_out

    clean_ver = version.lstrip("v")
    zip_path = dist_root / f"LiteYTM-v{clean_ver}-win64.zip"
    if zip_path.exists():
        zip_path.unlink()

    print(f"Creating {zip_path.name}...")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(app_out.rglob("*")):
            if file_path.is_file():
                arcname = Path("LiteYTM") / file_path.relative_to(app_out)
                zf.write(file_path, arcname)

    zip_mb = zip_path.stat().st_size / (1024 * 1024)
    digest = _sha256_file(zip_path)
    sums_path = dist_root / "SHA256SUMS.txt"
    sums_path.write_text(f"{digest}  {zip_path.name}\n", encoding="utf-8")
    print(f"Release archive ready: {zip_path} ({zip_mb:.1f} MB, SHA256={digest[:16]}...)")
    return zip_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Build standalone Windows release for Lite YTM")
    parser.add_argument("--version", default=APP_VERSION, help="Release version tag (e.g. v1.0.0)")
    parser.add_argument("--mpv-path", default=None, help="Path to mpv.exe to bundle into bin/")
    parser.add_argument("--deno-path", default=None, help="Path to deno.exe to bundle into bin/")
    parser.add_argument("--ytdlp-path", default=None, help="Optional path to yt-dlp.exe to bundle into bin/")
    parser.add_argument("--skip-zip", action="store_true", help="Build unpacked dist/LiteYTM only")
    args = parser.parse_args()

    build_release(
        version=args.version,
        mpv_path=args.mpv_path,
        deno_path=args.deno_path,
        ytdlp_path=args.ytdlp_path,
        skip_zip=args.skip_zip,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

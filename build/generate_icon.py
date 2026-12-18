from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QBuffer, QIODevice, QPointF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPixmap, QPolygonF

from app.ui.styles import DEFAULT_THEME_KEY, get_theme


def _render_png_bytes(size: int) -> bytes:
    theme = get_theme(DEFAULT_THEME_KEY)
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)

    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    scale = size / 64.0
    p.scale(scale, scale)

    p.setBrush(QColor(theme.void))
    p.setPen(QColor(theme.accent))
    p.drawRoundedRect(3, 3, 58, 58, 8, 8)

    p.setPen(QColor(theme.accent_alt))
    p.drawLine(10, 12, 18, 12)
    p.drawLine(46, 52, 54, 52)

    p.setBrush(QColor(theme.accent))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPolygon(QPolygonF([QPointF(24, 18), QPointF(24, 46), QPointF(48, 32)]))
    p.end()

    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pm.save(buf, "PNG")
    return bytes(buf.data())


def generate_ico(output_path: Path) -> Path:
    """Writes a valid multi-resolution PNG-in-ICO Windows icon without Pillow."""
    app = QGuiApplication.instance() or QGuiApplication([])
    _ = app
    sizes = [16, 32, 48, 64, 256]
    images = [(s, _render_png_bytes(s)) for s in sizes]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    directory = bytearray()
    payload = bytearray()

    for size, png_data in images:
        dim = 0 if size >= 256 else size
        entry = struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png_data), offset)
        directory.extend(entry)
        payload.extend(png_data)
        offset += len(png_data)

    output_path.write_bytes(header + bytes(directory) + bytes(payload))
    return output_path


if __name__ == "__main__":
    out = generate_ico(ROOT / "assets" / "icon.ico")
    print(f"Generated {out} ({out.stat().st_size} bytes)")

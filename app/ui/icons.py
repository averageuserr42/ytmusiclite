from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF


_ICON_CACHE: dict[tuple[str, str, int, bool], QIcon] = {}


def icon(name: str, color: str, size: int = 16, filled: bool = False) -> QIcon:
    """
    Renders a crisp, HiDPI-aware vector icon on a 16x16 logical grid
    with uniform 1.5px stroke weight (Material Symbols Sharp / SF Symbols inspired).
    """
    cache_key = (name, color, size, filled)
    cached = _ICON_CACHE.get(cache_key)
    if cached is not None:
        return cached

    dpr = 2  # Render at 2x for crisp edges on standard & HiDPI Windows displays
    def _render(alpha: float) -> QPixmap:
        pm = QPixmap(size * dpr, size * dpr)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)

        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        scale = size / 16.0
        p.scale(scale, scale)

        c = QColor(color)
        if alpha < 1.0:
            c.setAlphaF(c.alphaF() * alpha)
        pen = QPen(c, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap, Qt.PenJoinStyle.MiterJoin)
        p.setPen(pen)
        p.setBrush(c if filled else Qt.BrushStyle.NoBrush)

        _draw_glyph(p, name, c, filled)
        p.end()
        return pm

    qicon = QIcon(_render(1.0))
    qicon.addPixmap(_render(0.34), QIcon.Mode.Disabled)
    if len(_ICON_CACHE) > 256:
        _ICON_CACHE.clear()
    _ICON_CACHE[cache_key] = qicon
    return qicon


def _draw_glyph(p: QPainter, name: str, c: QColor, filled: bool) -> None:
    if name == "play":
        # Optically shifted right slightly so triangle feels visually centered
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawPolygon(QPolygonF([QPointF(4.5, 2.5), QPointF(4.5, 13.5), QPointF(13.5, 8.0)]))

    elif name == "pause":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRect(QRectF(3.8, 3.0, 2.8, 10.0))
        p.drawRect(QRectF(9.4, 3.0, 2.8, 10.0))

    elif name == "prev":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRect(QRectF(2.8, 3.2, 1.8, 9.6))
        p.drawPolygon(QPolygonF([QPointF(13.0, 3.2), QPointF(13.0, 12.8), QPointF(5.6, 8.0)]))

    elif name == "next":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawPolygon(QPolygonF([QPointF(3.0, 3.2), QPointF(3.0, 12.8), QPointF(10.4, 8.0)]))
        p.drawRect(QRectF(11.4, 3.2, 1.8, 9.6))

    elif name == "shuffle":
        path = QPainterPath()
        path.moveTo(2.0, 4.5)
        path.lineTo(5.2, 4.5)
        path.lineTo(10.2, 11.5)
        path.lineTo(13.5, 11.5)
        p.drawPath(path)

        path2 = QPainterPath()
        path2.moveTo(2.0, 11.5)
        path2.lineTo(5.2, 11.5)
        path2.lineTo(10.2, 4.5)
        path2.lineTo(13.5, 4.5)
        p.drawPath(path2)

        # Arrowheads
        p.drawLine(QPointF(11.5, 2.5), QPointF(13.8, 4.5))
        p.drawLine(QPointF(11.5, 6.5), QPointF(13.8, 4.5))
        p.drawLine(QPointF(11.5, 9.5), QPointF(13.8, 11.5))
        p.drawLine(QPointF(11.5, 13.5), QPointF(13.8, 11.5))

    elif name in ("repeat", "repeat_one"):
        # Top track going right
        p.drawLine(QPointF(2.5, 6.5), QPointF(2.5, 4.5))
        p.drawLine(QPointF(2.5, 4.5), QPointF(13.0, 4.5))
        p.drawLine(QPointF(11.0, 2.5), QPointF(13.2, 4.5))
        p.drawLine(QPointF(11.0, 6.5), QPointF(13.2, 4.5))
        # Bottom track going left
        p.drawLine(QPointF(13.5, 9.5), QPointF(13.5, 11.5))
        p.drawLine(QPointF(13.5, 11.5), QPointF(3.0, 11.5))
        p.drawLine(QPointF(5.0, 9.5), QPointF(2.8, 11.5))
        p.drawLine(QPointF(5.0, 13.5), QPointF(2.8, 11.5))
        if name == "repeat_one":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRect(QRectF(7.3, 6.3, 1.5, 3.6))

    elif name == "volume":
        p.setBrush(c)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(
            QPolygonF([
                QPointF(2.0, 6.0),
                QPointF(5.2, 6.0),
                QPointF(8.6, 3.2),
                QPointF(8.6, 12.8),
                QPointF(5.2, 10.0),
                QPointF(2.0, 10.0),
            ])
        )
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(c, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(7.5, 5.2, 4.2, 5.6), -48 * 16, 96 * 16)
        p.drawArc(QRectF(8.0, 3.2, 6.5, 9.6), -48 * 16, 96 * 16)

    elif name == "mute":
        p.setBrush(c)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(
            QPolygonF([
                QPointF(2.0, 6.0),
                QPointF(5.2, 6.0),
                QPointF(8.6, 3.2),
                QPointF(8.6, 12.8),
                QPointF(5.2, 10.0),
                QPointF(2.0, 10.0),
            ])
        )
        p.setPen(QPen(c, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap))
        p.drawLine(QPointF(10.8, 6.0), QPointF(14.2, 10.0))
        p.drawLine(QPointF(14.2, 6.0), QPointF(10.8, 10.0))

    elif name == "search":
        p.drawEllipse(QRectF(2.5, 2.5, 8.2, 8.2))
        p.drawLine(QPointF(9.6, 9.6), QPointF(13.6, 13.6))

    elif name == "plus":
        p.drawLine(QPointF(8.0, 3.0), QPointF(8.0, 13.0))
        p.drawLine(QPointF(3.0, 8.0), QPointF(13.0, 8.0))

    elif name == "link":
        p.drawLine(QPointF(6.0, 8.0), QPointF(10.0, 8.0))
        p.drawRoundedRect(QRectF(2.0, 5.2, 5.5, 5.6), 2.5, 2.5)
        p.drawRoundedRect(QRectF(8.5, 5.2, 5.5, 5.6), 2.5, 2.5)

    elif name == "edit":
        p.drawLine(QPointF(3.0, 13.0), QPointF(6.2, 12.4))
        p.drawLine(QPointF(3.0, 13.0), QPointF(3.6, 9.8))
        p.drawLine(QPointF(3.6, 9.8), QPointF(10.6, 2.8))
        p.drawLine(QPointF(6.2, 12.4), QPointF(13.2, 5.4))
        p.drawLine(QPointF(10.6, 2.8), QPointF(13.2, 5.4))

    elif name == "trash":
        p.drawLine(QPointF(2.5, 4.2), QPointF(13.5, 4.2))
        p.drawLine(QPointF(6.0, 2.4), QPointF(10.0, 2.4))
        p.drawRect(QRectF(4.2, 4.2, 7.6, 9.3))
        p.drawLine(QPointF(6.7, 6.8), QPointF(6.7, 11.2))
        p.drawLine(QPointF(9.3, 6.8), QPointF(9.3, 11.2))

    elif name == "up":
        p.drawLine(QPointF(3.5, 10.2), QPointF(8.0, 5.6))
        p.drawLine(QPointF(8.0, 5.6), QPointF(12.5, 10.2))

    elif name == "down":
        p.drawLine(QPointF(3.5, 5.8), QPointF(8.0, 10.4))
        p.drawLine(QPointF(8.0, 10.4), QPointF(12.5, 5.8))

    elif name == "save":
        p.drawPolygon(
            QPolygonF([
                QPointF(3.5, 2.5),
                QPointF(12.5, 2.5),
                QPointF(12.5, 13.5),
                QPointF(8.0, 10.2),
                QPointF(3.5, 13.5),
            ])
        )

    elif name == "clear":
        p.drawLine(QPointF(3.5, 3.5), QPointF(12.5, 12.5))
        p.drawLine(QPointF(12.5, 3.5), QPointF(3.5, 12.5))

    elif name == "tray":
        p.drawRect(QRectF(2.5, 2.5, 11.0, 11.0))
        p.drawLine(QPointF(6.0, 6.0), QPointF(10.5, 10.5))
        p.drawLine(QPointF(7.2, 10.5), QPointF(10.5, 10.5))
        p.drawLine(QPointF(10.5, 7.2), QPointF(10.5, 10.5))

    elif name == "play_next":
        p.drawLine(QPointF(2.5, 4.0), QPointF(10.5, 4.0))
        p.drawLine(QPointF(2.5, 8.0), QPointF(7.5, 8.0))
        p.drawLine(QPointF(2.5, 12.0), QPointF(7.5, 12.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawPolygon(QPolygonF([QPointF(9.5, 7.2), QPointF(9.5, 13.0), QPointF(14.0, 10.1)]))

    elif name == "queue_add":
        p.drawLine(QPointF(2.5, 4.0), QPointF(11.5, 4.0))
        p.drawLine(QPointF(2.5, 8.0), QPointF(8.5, 8.0))
        p.drawLine(QPointF(2.5, 12.0), QPointF(7.5, 12.0))
        p.drawLine(QPointF(11.5, 8.2), QPointF(11.5, 13.2))
        p.drawLine(QPointF(9.0, 10.7), QPointF(14.0, 10.7))

    elif name == "alert":
        p.drawEllipse(QRectF(2.2, 2.2, 11.6, 11.6))
        p.drawLine(QPointF(8.0, 5.2), QPointF(8.0, 8.8))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRect(QRectF(7.2, 10.4, 1.6, 1.6))

    elif name == "refresh":
        p.drawArc(QRectF(2.6, 2.6, 10.8, 10.8), 35 * 16, 290 * 16)
        p.drawLine(QPointF(10.8, 2.6), QPointF(13.4, 3.2))
        p.drawLine(QPointF(13.0, 6.0), QPointF(13.4, 3.2))

    elif name == "settings":
        # Clean 3-slider control glyph (Material / HIG crispness at 16x16)
        p.drawLine(QPointF(2.5, 4.2), QPointF(13.5, 4.2))
        p.drawLine(QPointF(2.5, 8.0), QPointF(13.5, 8.0))
        p.drawLine(QPointF(2.5, 11.8), QPointF(13.5, 11.8))
        p.setBrush(c)
        p.drawRect(QRectF(4.6, 2.8, 2.4, 2.8))
        p.drawRect(QRectF(9.4, 6.6, 2.4, 2.8))
        p.drawRect(QRectF(5.8, 10.4, 2.4, 2.8))

    elif name == "duck":
        # Downward volume attenuation chevron + bar
        p.drawLine(QPointF(2.5, 5.0), QPointF(2.5, 11.0))
        p.drawLine(QPointF(5.5, 7.2), QPointF(5.5, 11.0))
        p.drawLine(QPointF(11.0, 3.0), QPointF(11.0, 12.2))
        p.drawLine(QPointF(8.5, 9.6), QPointF(11.0, 12.4))
        p.drawLine(QPointF(13.5, 9.6), QPointF(11.0, 12.4))

    elif name == "voice":
        # Minimalist headset / voice comms glyph
        p.drawArc(QRectF(3.0, 2.6, 10.0, 10.0), 0, 180 * 16)
        p.drawRect(QRectF(2.5, 7.6, 2.4, 4.4))
        p.drawRect(QRectF(11.1, 7.6, 2.4, 4.4))
        p.drawLine(QPointF(12.2, 12.0), QPointF(9.4, 13.6))

    elif name in ("heart", "heart_filled"):
        path = QPainterPath()
        path.moveTo(8.0, 13.4)
        path.cubicTo(4.0, 10.4, 2.2, 8.2, 2.2, 5.7)
        path.cubicTo(2.2, 3.8, 3.6, 2.6, 5.3, 2.6)
        path.cubicTo(6.5, 2.6, 7.5, 3.3, 8.0, 4.3)
        path.cubicTo(8.5, 3.3, 9.5, 2.6, 10.7, 2.6)
        path.cubicTo(12.4, 2.6, 13.8, 3.8, 13.8, 5.7)
        path.cubicTo(13.8, 8.2, 12.0, 10.4, 8.0, 13.4)
        path.closeSubpath()
        if name == "heart_filled":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
        p.drawPath(path)

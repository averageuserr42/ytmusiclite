from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QFrame, QWidget

from app.ui.queue_widget import SeekSlider
from app.ui.styles import ThemeTokens


# ── Native Windows DWM Dark Titlebar + Caption/Border Tinting ─────────────

def _hex_to_colorref(hex_color: str) -> int:
    """Converts '#RRGGBB' to Win32 COLORREF (0x00BBGGRR)."""
    c = QColor(hex_color)
    return (c.blue() << 16) | (c.green() << 8) | c.red()


def apply_windows_titlebar_theme(hwnd: int, theme: ThemeTokens) -> None:
    """
    Colors the native Windows 10/11 titlebar and border to seamlessly match the active theme.
    Zero overhead, preserves native Aero Snap / resize / minimize animations.
    """
    if sys.platform != "win32" or not hwnd:
        return
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
        dwm_set = dwmapi.DwmSetWindowAttribute
        dwm_set.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        dwm_set.restype = ctypes.c_long

        dark = ctypes.c_int(1)
        dwm_set(ctypes.c_void_p(hwnd), 20, ctypes.byref(dark), ctypes.sizeof(dark))
        dwm_set(ctypes.c_void_p(hwnd), 19, ctypes.byref(dark), ctypes.sizeof(dark))

        caption_cr = ctypes.c_uint(_hex_to_colorref(theme.void))
        text_cr = ctypes.c_uint(_hex_to_colorref(theme.text_soft))
        border_cr = ctypes.c_uint(_hex_to_colorref(theme.border_strong))
        dwm_set(ctypes.c_void_p(hwnd), 35, ctypes.byref(caption_cr), ctypes.sizeof(caption_cr))
        dwm_set(ctypes.c_void_p(hwnd), 36, ctypes.byref(text_cr), ctypes.sizeof(text_cr))
        dwm_set(ctypes.c_void_p(hwnd), 34, ctypes.byref(border_cr), ctypes.sizeof(border_cr))
    except Exception:
        pass


# ── Procedural Cached Background Canvas (0% GPU in tray) ──────────────────

class ThemeSurfaceCanvas(QWidget):
    """
    Paints a theme-specific cached procedural backdrop across the main window:
    - 'ascii_room': stippled ASCII dot+'+' matrix + subtle moonlight/lamp ambient washes
    - 'brushed_metal': micro-brushed dark gunmetal / anodized chassis grain (Retro-Future)
    - 'cyber_gradient': deep midnight-blue -> violet -> magenta gradient + subtle cyber HUD grid
    - 'flat': solid flat void (Minimal)
    """

    def __init__(self, theme: ThemeTokens, parent=None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._tile: QPixmap | None = None
        self._rebuild_tile()

    def set_theme(self, theme: ThemeTokens) -> None:
        self._theme = theme
        self._rebuild_tile()
        self.update()

    def _rebuild_tile(self) -> None:
        t = self._theme
        pat = t.bg_pattern
        bg = QColor(t.void)
        fg = QColor(t.dot_color)

        if pat == "flat":
            self._tile = None
            return

        if pat == "ascii_room":
            tile = QPixmap(24, 24)
            tile.fill(Qt.GlobalColor.transparent)
            p = QPainter(tile)
            soft_dot = QColor(fg)
            soft_dot.setAlpha(155)
            p.setPen(soft_dot)
            p.drawPoint(4, 4)
            p.drawPoint(16, 4)
            p.drawPoint(4, 16)
            cross = QColor(fg)
            cross.setAlpha(125)
            p.setPen(cross)
            p.drawLine(15, 16, 17, 16)
            p.drawLine(16, 15, 16, 17)
            p.end()
            self._tile = tile
            return

        if pat == "brushed_metal":
            tile = QPixmap(64, 16)
            tile.fill(bg)
            p = QPainter(tile)
            light = QColor(fg)
            light.setAlpha(110)
            dark = QColor("#000000")
            dark.setAlpha(55)
            offsets = (0, 11, 27, 41, 7, 33, 19, 51, 3, 29, 45, 13, 37, 23, 57, 9)
            for y, x0 in enumerate(offsets):
                p.setPen(light if y % 2 == 0 else dark)
                x1 = x0 + 22
                if x1 < 64:
                    p.drawLine(x0, y, x1, y)
                else:
                    p.drawLine(x0, y, 63, y)
                    p.drawLine(0, y, x1 - 64, y)
                if y % 3 == 0:
                    p.drawLine(0, y, 63, y)
            p.end()
            self._tile = tile
            return

        if pat == "cyber_gradient":
            # Crisp subtle cyber HUD coordinate grid + fine scanlines over transparent tile
            tile = QPixmap(32, 32)
            tile.fill(Qt.GlobalColor.transparent)
            p = QPainter(tile)
            grid = QColor(t.accent)
            grid.setAlpha(16)
            p.setPen(grid)
            p.drawLine(0, 0, 31, 0)
            p.drawLine(0, 0, 0, 31)
            scan = QColor("#000000")
            scan.setAlpha(28)
            p.setPen(scan)
            for y in range(2, 32, 4):
                p.drawLine(0, y, 31, y)
            p.end()
            self._tile = tile
            return

        if pat == "noir_grain":
            # Subtle deterministic vintage noir film-grain tile (deadlockplus.app style, zero flicker)
            tile = QPixmap(64, 64)
            tile.fill(Qt.GlobalColor.transparent)
            p = QPainter(tile)
            warm = QColor(t.accent_alt)
            warm.setAlpha(13)
            dark = QColor("#000000")
            dark.setAlpha(20)
            seed = 1337
            for _ in range(340):
                seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
                gx = (seed >> 16) % 64
                seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
                gy = (seed >> 16) % 64
                p.setPen(warm if (seed & 1) else dark)
                p.drawPoint(gx, gy)
            p.end()
            self._tile = tile
            return

        self._tile = None

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        t = self._theme
        w, h = self.width(), self.height()

        if t.bg_pattern == "cyber_gradient":
            # Rich diagonal midnight-blue -> deep violet -> subtle magenta neon gradient
            bg_grad = QLinearGradient(0, 0, w, h)
            bg_grad.setColorAt(0.0, QColor("#060A1B"))
            bg_grad.setColorAt(0.52, QColor("#0E0924"))
            bg_grad.setColorAt(1.0, QColor("#1B092A"))
            p.fillRect(event.rect(), bg_grad)

            # Soft electric cyan corner aura (top-left) & neon violet aura (bottom-right)
            c_glow = QRadialGradient(QPointF(w * 0.12, h * 0.08), max(w, h) * 0.45)
            c1 = QColor(t.accent)
            c1.setAlpha(28)
            c_glow.setColorAt(0.0, c1)
            c_glow.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.fillRect(event.rect(), c_glow)

            v_glow = QRadialGradient(QPointF(w * 0.88, h * 0.92), max(w, h) * 0.5)
            v1 = QColor(t.grad_end or t.border_strong)
            v1.setAlpha(30)
            v_glow.setColorAt(0.0, v1)
            v_glow.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.fillRect(event.rect(), v_glow)

            if self._tile is not None:
                p.drawTiledPixmap(event.rect(), self._tile, event.rect().topLeft())

        elif t.bg_pattern == "ascii_room":
            # Crisp dark night-room canvas with subtle cool moonlight wash top-right + ASCII dot matrix
            p.fillRect(event.rect(), QColor(t.void))
            moon = QRadialGradient(QPointF(w * 0.82, h * 0.14), max(w, h) * 0.45)
            m_col = QColor(t.accent_alt)
            m_col.setAlpha(18)
            moon.setColorAt(0.0, m_col)
            moon.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.fillRect(event.rect(), moon)

            if self._tile is not None:
                p.drawTiledPixmap(event.rect(), self._tile, event.rect().topLeft())

        elif t.bg_pattern == "noir_grain":
            # Warm espresso-noir canvas + gentle top-center brass radial wash + soft vintage film grain
            p.fillRect(event.rect(), QColor(t.void))
            top_glow = QRadialGradient(QPointF(w * 0.5, -h * 0.08), max(w, h) * 0.62)
            g0 = QColor(t.accent_alt)
            g0.setAlpha(20)
            top_glow.setColorAt(0.0, g0)
            top_glow.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.fillRect(event.rect(), top_glow)
            if self._tile is not None:
                p.drawTiledPixmap(event.rect(), self._tile, event.rect().topLeft())

        elif self._tile is not None:
            p.drawTiledPixmap(event.rect(), self._tile, event.rect().topLeft())
        else:
            p.fillRect(event.rect(), QColor(t.void))

        p.end()


# ── Distinct Architectural Frames (ASCII TUI / Hardware Bezel / Cyber Chamfer) ─

class ImmersiveFrame(QFrame):
    """
    Paints distinct structural geometry matching each theme's physical/visual world:
    - 'ascii_tui': stippled ASCII dotted box frames, '+' corner nodes, fairy lights & lamp stipple wash
    - 'hardware_bezel': machined chamfer highlights, slotted corner screws, and cooling vent grooves
    - 'cyber_chamfer': true 45-deg cut-corner HUD polygon with cyan->violet->magenta gradient border
    - 'flat': standard QSS frame only
    """

    def __init__(self, theme: ThemeTokens, *, role: str = "panel", parent=None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._role = role  # "header" | "panel" | "deck"

    def set_theme(self, theme: ThemeTokens) -> None:
        self._theme = theme
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        t = self._theme
        style = t.frame_style
        if style not in ("ascii_tui", "cyber_chamfer", "deco_brass"):
            super().paintEvent(event)

        if style == "flat":
            return

        p = QPainter(self)
        r = self.rect()
        x1, y1, x2, y2 = r.left(), r.top(), r.right(), r.bottom()
        w, h = r.width(), r.height()

        if style == "ascii_tui":
            self._paint_ascii_tui(p, t, x1, y1, x2, y2, w, h)
        elif style == "cyber_chamfer":
            self._paint_cyber_chamfer(p, t, x1, y1, x2, y2, w, h)
        elif style == "hardware_bezel":
            self._paint_hardware_bezel(p, t, x1, y1, x2, y2, w, h)
        elif style == "deco_brass":
            self._paint_deco_brass(p, t, x1, y1, x2, y2, w, h)

        p.end()

    def _paint_ascii_tui(
        self, p: QPainter, t: ThemeTokens, x1: int, y1: int, x2: int, y2: int, w: int, h: int
    ) -> None:
        # Solid calm dark TUI interior
        p.fillRect(QRect(x1 + 1, y1 + 1, max(0, w - 2), max(0, h - 2)), QColor(t.surface))

        # Quiet solid hairline perimeter (eliminates visual shimmer of dotted/dashed lines)
        p.setPen(QPen(QColor(t.border), 1))
        p.drawRect(QRect(x1, y1, max(0, w - 1), max(0, h - 1)))

        if self._role == "deck":
            # Crisp warm amber top edge line over deck
            top_accent = QColor(t.accent)
            top_accent.setAlpha(215)
            p.setPen(QPen(top_accent, 1))
            p.drawLine(x1 + 8, y1, x2 - 8, y1)

        # Crisp ASCII box-drawing corner brackets (┌ ┐ └ ┘)
        tick = 7
        bracket_col = QColor(t.accent if self._role == "deck" else t.border_strong)
        p.setPen(QPen(bracket_col, 1))
        p.drawLine(x1, y1, x1 + tick, y1)
        p.drawLine(x1, y1, x1, y1 + tick)
        p.drawLine(x2 - tick, y1, x2, y1)
        p.drawLine(x2, y1, x2, y1 + tick)
        p.drawLine(x1, y2, x1 + tick, y2)
        p.drawLine(x1, y2 - tick, x1, y2)
        p.drawLine(x2 - tick, y2, x2, y2)
        p.drawLine(x2, y2 - tick, x2, y2)

    def _paint_cyber_chamfer(
        self, p: QPainter, t: ThemeTokens, x1: int, y1: int, x2: int, y2: int, w: int, h: int
    ) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cut = 11.0 if self._role != "header" else 9.0
        # 45-deg cut top-right and bottom-left corners (signature Cyberpunk HUD silhouette)
        poly = QPolygonF(
            [
                QPointF(x1 + 0.5, y1 + 0.5),
                QPointF(x2 - cut, y1 + 0.5),
                QPointF(x2 - 0.5, y1 + cut),
                QPointF(x2 - 0.5, y2 - 0.5),
                QPointF(x1 + cut, y2 - 0.5),
                QPointF(x1 + 0.5, y2 - cut),
            ]
        )
        path = QPainterPath()
        path.addPolygon(poly)
        path.closeSubpath()

        # Subtle dark indigo -> deep violet translucent panel fill
        fill_grad = QLinearGradient(x1, y1, x2, y2)
        fill_grad.setColorAt(0.0, QColor("#0E1128"))
        fill_grad.setColorAt(1.0, QColor("#150E2D"))
        p.fillPath(path, fill_grad)

        # Top cyber neon glow wash on deck
        if self._role == "deck":
            p.save()
            p.setClipPath(path)
            wash = QLinearGradient(x1, y1, x2, y1)
            w0 = QColor(t.accent)
            w0.setAlpha(45)
            w1 = QColor(t.grad_mid or t.border_strong)
            w1.setAlpha(40)
            w2 = QColor(t.grad_end or t.accent_alt)
            w2.setAlpha(35)
            wash.setColorAt(0.0, w0)
            wash.setColorAt(0.55, w1)
            wash.setColorAt(1.0, w2)
            p.fillRect(QRect(x1, y1, w, 4), wash)
            p.restore()

        # Vibrant Cyan -> Violet -> Magenta gradient chamfered border
        edge_grad = QLinearGradient(x1, y1, x2, y2)
        edge_grad.setColorAt(0.0, QColor(t.accent))
        edge_grad.setColorAt(0.55, QColor(t.grad_mid or t.border_strong))
        edge_grad.setColorAt(1.0, QColor(t.grad_end or t.accent_alt))
        pen_w = 1.5 if self._role == "deck" else 1.2
        p.setPen(QPen(edge_grad, pen_w))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

        # Crisp bright highlight along the 45-deg chamfer edges (never overlaps child widgets)
        if self._role in ("deck", "header"):
            p.setPen(QPen(QColor(t.accent_hover), 1.8))
            p.drawLine(QPointF(x1 + 2, y1 + 1.5), QPointF(x1 + 22, y1 + 1.5))
            p.setPen(QPen(QColor(t.grad_end or t.accent_alt), 2.0))
            p.drawLine(QPointF(x2 - cut, y1 + 0.5), QPointF(x2 - 0.5, y1 + cut))
            p.setPen(QPen(QColor(t.accent), 2.0))
            p.drawLine(QPointF(x1 + 0.5, y2 - cut), QPointF(x1 + cut, y2 - 0.5))

    def _paint_hardware_bezel(
        self, p: QPainter, t: ThemeTokens, x1: int, y1: int, x2: int, y2: int, w: int, h: int
    ) -> None:
        # Subtle warm faceplate lamp glow on deck (Amber)
        if self._role == "deck" and t.lamp_glow:
            grad = QLinearGradient(0, y1 + 2, 0, y1 + 30)
            g0 = QColor(t.accent)
            g0.setAlpha(24)
            g1 = QColor(t.accent)
            g1.setAlpha(0)
            grad.setColorAt(0.0, g0)
            grad.setColorAt(1.0, g1)
            p.fillRect(QRect(x1 + 2, y1 + 2, max(0, w - 4), 28), grad)

        # Top brushed chamfer glint
        hi = QColor(t.text)
        hi.setAlpha(26)
        p.setPen(QPen(hi, 1))
        top_y = y1 + (2 if self._role == "deck" else 1)
        p.drawLine(x1 + 2, top_y, x2 - 2, top_y)

        if self._role in ("deck", "header"):
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            # 4 machined recessed screw heads with tiny diagonal slots
            screw_bg = QColor(t.void)
            screw_rim = QColor(t.border_strong)
            screw_rim.setAlpha(200)
            inset_x = 7.0
            inset_y = 7.5 if self._role == "deck" else 6.5
            for cx, cy in (
                (x1 + inset_x, y1 + inset_y),
                (x2 - inset_x, y1 + inset_y),
                (x1 + inset_x, y2 - inset_y),
                (x2 - inset_x, y2 - inset_y),
            ):
                p.setPen(QPen(screw_rim, 0.9))
                p.setBrush(screw_bg)
                p.drawEllipse(QPointF(cx, cy), 2.3, 2.3)
                p.drawLine(QPointF(cx - 1.3, cy + 1.1), QPointF(cx + 1.3, cy - 1.1))
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        # Machined horizontal cooling / speaker vent grooves along the far left & right deck margins
        if self._role == "deck" and h >= 76:
            slot_dark = QColor("#070708")
            slot_hi = QColor(t.border_strong)
            slot_hi.setAlpha(95)
            cy_mid = h // 2
            for dy in (-12, -6, 0, 6, 12):
                sy = y1 + cy_mid + dy
                for sx in (x1 + 4, x2 - 9):
                    p.setPen(slot_dark)
                    p.drawLine(sx, sy, sx + 5, sy)
                    p.setPen(slot_hi)
                    p.drawLine(sx, sy + 1, sx + 5, sy + 1)

    def _paint_deco_brass(
        self, p: QPainter, t: ThemeTokens, x1: int, y1: int, x2: int, y2: int, w: int, h: int
    ) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rad = float(t.radius)
        card_rect = QRectF(x1 + 0.5, y1 + 0.5, max(0.0, w - 1.0), max(0.0, h - 1.0))

        # Airy warm espresso-umber tonal elevation with whisper-soft brass edge (zero harsh cage lines)
        surf = QLinearGradient(x1, y1, x1, y2)
        surf.setColorAt(0.0, QColor("#201B16"))
        surf.setColorAt(1.0, QColor(t.surface))
        edge = QColor(t.border)
        edge.setAlpha(185)
        p.setPen(QPen(edge, 1.0))
        p.setBrush(surf)
        p.drawRoundedRect(card_rect, rad, rad)

        brass = QColor(t.accent_alt)
        jade = QColor(t.accent)

        if self._role == "deck":
            # Soft breathing hairline shimmer along top edge (no sharp corner brackets)
            top_grad = QLinearGradient(x1 + 16, y1, x2 - 16, y1)
            j_soft = QColor(jade)
            j_soft.setAlpha(95)
            b_soft = QColor(brass)
            b_soft.setAlpha(125)
            top_grad.setColorAt(0.0, QColor(0, 0, 0, 0))
            top_grad.setColorAt(0.25, j_soft)
            top_grad.setColorAt(0.5, b_soft)
            top_grad.setColorAt(0.75, j_soft)
            top_grad.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setPen(QPen(top_grad, 1.2))
            p.drawLine(QPointF(x1 + 12, y1 + 0.8), QPointF(x2 - 12, y1 + 0.8))

        elif self._role == "header":
            # Miniature Art Deco 8-point occult compass emblem on the left (echoes deadlockplus.app)
            cx = x1 + 20.0
            cy = y1 + h / 2.0
            rim = QColor(brass)
            rim.setAlpha(190)
            p.setPen(QPen(rim, 1.0))
            p.setBrush(QColor(t.void))
            p.drawEllipse(QPointF(cx, cy), 8.0, 8.0)
            star = QPolygonF(
                [
                    QPointF(cx, cy - 6.0),
                    QPointF(cx + 1.6, cy - 1.6),
                    QPointF(cx + 6.0, cy),
                    QPointF(cx + 1.6, cy + 1.6),
                    QPointF(cx, cy + 6.0),
                    QPointF(cx - 1.6, cy + 1.6),
                    QPointF(cx - 6.0, cy),
                    QPointF(cx - 1.6, cy - 1.6),
                ]
            )
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(brass)
            p.drawPolygon(star)
            p.setBrush(jade)
            p.drawEllipse(QPointF(cx, cy), 1.8, 1.8)


# ── Instrumentation Seek Slider with Calibrated Ruler Ticks ───────────────

class RulerSeekSlider(SeekSlider):
    """SeekSlider that paints calibrated instrumentation ruler ticks underneath when enabled."""

    def __init__(self, theme: ThemeTokens, orientation: Qt.Orientation, parent=None) -> None:
        super().__init__(orientation, parent)
        self._theme = theme
        self.setMinimumHeight(20)

    def set_theme(self, theme: ThemeTokens) -> None:
        self._theme = theme
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._theme.show_ruler:
            p = QPainter(self)
            tick_col = QColor(self._theme.border_strong)
            tick_col.setAlpha(120)
            p.setPen(QPen(tick_col, 1))
            w = self.width()
            y_base = self.height() - 1
            step = 14
            for i, x in enumerate(range(6, max(7, w - 6), step)):
                h = 4 if i % 4 == 0 else 2
                p.drawLine(x, y_base - h, x, y_base)
            p.end()
        super().paintEvent(event)


# ── Tri-Mode Audio Level Meter (ASCII Wave / Hardware LED VU / Cyber Spectrum) ─

_ASCII_EQ_FRAMES = (
    "▁▃▅▂▆▃",
    "▂▅▃▆▄▂",
    "▃▂▆▄▂▅",
    "▅▄▂▃▇▃",
    "▂▆▄▅▂▄",
    "▄▂▅▃▆▂",
)

_VU_LEVEL_FRAMES = (4, 6, 5, 7, 4, 6)  # Out of 8 LED segments

_CYBER_BAR_FRAMES = (
    (4, 9, 13, 7, 11, 6, 10, 4),
    (7, 12, 8, 13, 6, 10, 5, 8),
    (5, 8, 11, 6, 13, 9, 7, 11),
    (9, 6, 13, 10, 5, 12, 8, 6),
    (6, 11, 7, 9, 12, 5, 11, 7),
    (8, 5, 10, 12, 7, 8, 13, 5),
)


class AudioMeterWidget(QWidget):
    """
    Zero-polling audio activity indicator driven solely by mpv's 4 Hz time-pos events.
    - 'ascii': monospace waveform (ASCII Night / Minimal)
    - 'vu_led': recessed smoked-glass 8-LED hardware VU meter (Retro-Future)
    - 'cyber_bars': 8-bar cyan->violet->magenta spectrum analyzer (Cyberpunk Pulse)
    """

    def __init__(self, theme: ThemeTokens, parent=None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._playing = False
        self._step = 0
        self._mono_font = QFont(theme.mono_font, 9)
        self._mono_font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFixedSize(58, 18)
        self.setToolTip("Audio activity (pauses in tray for 0% GPU)")

    def set_theme(self, theme: ThemeTokens) -> None:
        self._theme = theme
        self._mono_font = QFont(theme.mono_font, 9)
        self._mono_font.setStyleHint(QFont.StyleHint.Monospace)
        self.update()

    def set_playing(self, playing: bool) -> None:
        if self._playing != playing:
            self._playing = playing
            self.update()

    def tick(self) -> None:
        if not self._playing or not self.isVisible():
            return
        self._step = (self._step + 1) % len(_ASCII_EQ_FRAMES)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: ARG002
        p = QPainter(self)
        t = self._theme

        if t.meter_style == "vu_led":
            well = QRect(0, 1, self.width() - 1, self.height() - 2)
            p.fillRect(well, QColor(t.surface_inner))
            p.setPen(QPen(QColor(t.border), 1))
            p.drawRect(well)

            segs = 8
            lit = _VU_LEVEL_FRAMES[self._step] if self._playing else 0
            seg_w = 4
            gap = 2
            total_w = segs * seg_w + (segs - 1) * gap
            x0 = (self.width() - total_w) // 2
            y0 = 4
            h = 10
            unlit_col = QColor(t.border)
            unlit_col.setAlpha(140)
            for i in range(segs):
                if i < lit:
                    col = QColor(t.danger if i >= 7 else (t.accent_alt if i >= 5 else t.accent))
                else:
                    col = unlit_col
                p.fillRect(QRect(x0 + i * (seg_w + gap), y0, seg_w, h), col)

        elif t.meter_style == "cyber_bars":
            # 8 vertical cyan -> violet -> magenta spectrum bars with peak-cap dots
            heights = _CYBER_BAR_FRAMES[self._step] if self._playing else (2, 2, 2, 2, 2, 2, 2, 2)
            bar_w = 4
            gap = 2
            total_w = 8 * bar_w + 7 * gap
            x0 = (self.width() - total_w) // 2
            base_y = self.height() - 2
            grad = QLinearGradient(x0, 0, x0 + total_w, 0)
            grad.setColorAt(0.0, QColor(t.accent))
            grad.setColorAt(0.55, QColor(t.grad_mid or t.border_strong))
            grad.setColorAt(1.0, QColor(t.grad_end or t.accent_alt))
            for i, bh in enumerate(heights):
                bx = x0 + i * (bar_w + gap)
                if self._playing:
                    p.fillRect(QRect(bx, base_y - bh, bar_w, bh), grad)
                    peak = QColor("#FFFFFF")
                    peak.setAlpha(185)
                    p.fillRect(QRect(bx, max(1, base_y - bh - 2), bar_w, 1), peak)
                else:
                    idle = QColor(t.border_strong)
                    idle.setAlpha(110)
                    p.fillRect(QRect(bx, base_y - 2, bar_w, 2), idle)

        elif t.meter_style == "deco_bars":
            # Open, borderless floating rounded jade -> brass Deco audio bars (airy, zero box outline)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            heights = _CYBER_BAR_FRAMES[self._step][:7] if self._playing else (2, 2, 2, 2, 2, 2, 2)
            bar_w = 4
            gap = 3
            total_w = 7 * bar_w + 6 * gap
            x0 = (self.width() - total_w) // 2
            mid_y = self.height() / 2.0
            grad = QLinearGradient(x0, 0, x0 + total_w, 0)
            grad.setColorAt(0.0, QColor(t.accent))
            grad.setColorAt(1.0, QColor(t.accent_alt))
            p.setPen(Qt.PenStyle.NoPen)
            for i, bh in enumerate(heights):
                bx = x0 + i * (bar_w + gap)
                hh = max(2.0, min(12.0, float(bh)))
                if self._playing:
                    p.setBrush(grad)
                    p.drawRoundedRect(QRectF(bx, mid_y - hh / 2.0, bar_w, hh), 1.5, 1.5)
                else:
                    idle = QColor(t.border_strong)
                    idle.setAlpha(80)
                    p.setBrush(idle)
                    p.drawRoundedRect(QRectF(bx, mid_y - 1.0, bar_w, 2.0), 1.0, 1.0)

        else:
            p.setFont(self._mono_font)
            text = _ASCII_EQ_FRAMES[self._step] if self._playing else "──────"
            p.setPen(QColor(t.accent if self._playing else t.text_muted))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, text)

        p.end()

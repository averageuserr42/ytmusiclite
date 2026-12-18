from __future__ import annotations

from PySide6.QtCore import QModelIndex, QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QDropEvent,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QLabel,
    QListWidget,
    QSizePolicy,
    QSlider,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from app.ui.styles import ThemeTokens


ROLE_INDEX = Qt.ItemDataRole.UserRole + 1
ROLE_TITLE = Qt.ItemDataRole.UserRole + 2
ROLE_ARTIST = Qt.ItemDataRole.UserRole + 3
ROLE_DURATION = Qt.ItemDataRole.UserRole + 4
ROLE_IS_ACTIVE = Qt.ItemDataRole.UserRole + 5
ROLE_UNAVAILABLE = Qt.ItemDataRole.UserRole + 6


class DotGridWidget(QWidget):
    """Lightweight central canvas with a cached ASCII dot-matrix wallpaper background (0% GPU in tray)."""

    def __init__(self, bg_color: str = "#0B0D10", dot_color: str = "#232B36", parent=None) -> None:
        super().__init__(parent)
        self._bg_color = bg_color
        self._dot_color = dot_color
        self._tile: QPixmap | None = None
        self._rebuild_tile()

    def set_colors(self, bg_color: str, dot_color: str) -> None:
        if bg_color == self._bg_color and dot_color == self._dot_color:
            return
        self._bg_color = bg_color
        self._dot_color = dot_color
        self._rebuild_tile()
        self.update()

    def _rebuild_tile(self) -> None:
        tile = QPixmap(12, 12)
        tile.fill(QColor(self._bg_color))
        painter = QPainter(tile)
        painter.setPen(QColor(self._dot_color))
        painter.drawPoint(2, 2)
        painter.end()
        self._tile = tile

    def paintEvent(self, event: QPaintEvent) -> None:
        if self._tile is None:
            return
        painter = QPainter(self)
        painter.drawTiledPixmap(event.rect(), self._tile, event.rect().topLeft())
        painter.end()


class TrackRowDelegate(QStyledItemDelegate):
    """
    Renders clean, Apple HIG / M3-aligned track rows without creating per-row child widgets:
    [01 / ▶]  Title — Artist                              [03:11 / Unavailable]
    """

    def __init__(self, theme: ThemeTokens, parent=None) -> None:
        super().__init__(parent)
        self._theme = theme
        self._mono_font = QFont("Cascadia Mono", 10)
        self._mono_font.setStyleHint(QFont.StyleHint.Monospace)
        self._title_font = QFont("Segoe UI", 10)
        self._title_bold_font = QFont("Segoe UI", 10)
        self._title_bold_font.setWeight(QFont.Weight.DemiBold)
        self._artist_font = QFont("Segoe UI", 10)

    def set_theme(self, theme: ThemeTokens) -> None:
        self._theme = theme

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        return QSize(option.rect.width(), 34)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = option.rect
        is_selected = bool(option.state & QStyle.StateFlag.State_Selected)
        is_hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        is_active = bool(index.data(ROLE_IS_ACTIVE))
        is_unavail = bool(index.data(ROLE_UNAVAILABLE))

        # Row background
        bg_rect = rect.adjusted(1, 1, -1, -1)
        if is_selected:
            painter.fillRect(bg_rect, QColor(self._theme.surface_active))
            painter.fillRect(QRect(bg_rect.left(), bg_rect.top(), 2, bg_rect.height()), QColor(self._theme.accent))
        elif is_hovered:
            painter.fillRect(bg_rect, QColor(self._theme.surface_hover))

        idx_num = int(index.data(ROLE_INDEX) or 0)
        title = str(index.data(ROLE_TITLE) or "")
        artist = str(index.data(ROLE_ARTIST) or "")
        duration = str(index.data(ROLE_DURATION) or "--:--")

        # Left column: 32px wide for tabular index or active play glyph
        left_w = 34
        left_rect = QRect(rect.left() + 8, rect.top(), left_w, rect.height())
        if is_active and not is_unavail:
            cx = left_rect.left() + 10
            cy = rect.center().y()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(self._theme.accent))
            tri = QPolygonF([QPointF(cx - 3.5, cy - 4.5), QPointF(cx - 3.5, cy + 4.5), QPointF(cx + 4.5, cy)])
            painter.drawPolygon(tri)
        else:
            painter.setFont(self._mono_font)
            painter.setPen(QColor(self._theme.danger if is_unavail else self._theme.text_muted))
            painter.drawText(
                left_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                f"{idx_num:02d}",
            )

        # Right column: right-aligned duration or Unavailable tag
        right_text = "Unavailable" if is_unavail else duration
        painter.setFont(self._mono_font)
        right_fm = QFontMetrics(self._mono_font)
        right_w = max(56, right_fm.horizontalAdvance(right_text) + 12)
        right_rect = QRect(rect.right() - right_w - 10, rect.top(), right_w, rect.height())
        painter.setPen(QColor(self._theme.danger if is_unavail else self._theme.text_muted))
        painter.drawText(right_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, right_text)

        # Middle column: Title + muted Artist (elided cleanly)
        mid_left = left_rect.right() + 4
        mid_right = right_rect.left() - 12
        mid_w = max(20, mid_right - mid_left)

        title_font = QFont(self._title_bold_font if is_active else self._title_font)
        if is_unavail:
            title_font.setStrikeOut(True)
        painter.setFont(title_font)
        title_fm = QFontMetrics(title_font)

        if is_unavail:
            title_color = QColor(self._theme.danger)
        elif is_active:
            title_color = QColor(self._theme.accent)
        else:
            title_color = QColor(self._theme.text)

        artist_suffix = f"  ·  {artist}" if artist else ""
        artist_fm = QFontMetrics(self._artist_font)
        title_w = title_fm.horizontalAdvance(title)

        if artist_suffix and title_w < mid_w - 40:
            # Draw full title, then elided artist next to it
            painter.setPen(title_color)
            painter.drawText(
                QRect(mid_left, rect.top(), title_w + 4, rect.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                title,
            )
            rem_w = mid_w - title_w - 2
            elided_artist = artist_fm.elidedText(artist_suffix, Qt.TextElideMode.ElideRight, rem_w)
            painter.setFont(self._artist_font)
            painter.setPen(QColor(self._theme.text_muted))
            painter.drawText(
                QRect(mid_left + title_w + 2, rect.top(), rem_w, rect.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                elided_artist,
            )
        else:
            elided_title = title_fm.elidedText(title, Qt.TextElideMode.ElideRight, mid_w)
            painter.setPen(title_color)
            painter.drawText(
                QRect(mid_left, rect.top(), mid_w, rect.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                elided_title,
            )

        painter.restore()


class ReorderableListWidget(QListWidget):
    """QListWidget with smooth internal Drag & Drop that emits exact (from_idx, to_idx) moves."""

    item_moved = Signal(int, int)
    delete_pressed = Signal(int)
    enter_pressed = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setMouseTracking(True)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.source() is not self:
            event.ignore()
            return

        from_row = self.currentRow()
        dragged_item = self.currentItem()
        if from_row < 0 or dragged_item is None:
            event.ignore()
            return

        super().dropEvent(event)
        to_row = self.row(dragged_item)
        if to_row >= 0 and to_row != from_row:
            self.item_moved.emit(from_row, to_row)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        row = self.currentRow()
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and row >= 0:
            self.delete_pressed.emit(row)
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and row >= 0:
            self.enter_pressed.emit(row)
            return
        super().keyPressEvent(event)


class ElidedLabel(QLabel):
    """Single-line label that elides overflow with '…' so long titles never shift sibling layouts."""

    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__(text, parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: ARG002
        painter = QPainter(self)
        fm = QFontMetrics(self.font())
        elided = fm.elidedText(self.text(), Qt.TextElideMode.ElideRight, max(0, self.width()))
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(self.rect(), self.alignment() | Qt.AlignmentFlag.AlignVCenter, elided)
        painter.end()


class SeekSlider(QSlider):
    """Horizontal slider that jumps directly to clicked positions (like Spotify/YouTube)."""

    clicked_value = Signal(int)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.maximum() > self.minimum():
            val = QStyle.sliderValueFromPosition(
                self.minimum(),
                self.maximum(),
                int(event.position().x()),
                self.width(),
            )
            self.setValue(val)
            self.clicked_value.emit(val)
        super().mousePressEvent(event)

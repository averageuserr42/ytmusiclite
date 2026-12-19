from __future__ import annotations

import base64
import ctypes
import gc
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QByteArray, QPoint, QPointF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QColor, QIcon, QKeySequence, QPainter, QPixmap, QPolygonF, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSplitter,
    QStackedWidget,
    QSystemTrayIcon,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.hotkeys import GlobalHotkeyManager
from app.models import Playlist, RepeatMode, Track, format_duration
from app.mpv_engine import MpvEngine
from app.queue_manager import QueueManager
from app.storage import Storage
from app.updater import update_ytdlp_binary
from app.ui.icons import icon as glyph_icon
from app.ui.queue_widget import (
    ROLE_ARTIST,
    ROLE_DURATION,
    ROLE_INDEX,
    ROLE_IS_ACTIVE,
    ROLE_TITLE,
    ROLE_UNAVAILABLE,
    DotGridWidget,
    ElidedLabel,
    ReorderableListWidget,
    SeekSlider,
    TrackRowDelegate,
)
from app.ui.styles import DEFAULT_THEME_KEY, THEMES, ThemeTokens, build_stylesheet, get_theme
from app.yt_service import YouTubeService


_ASCII_EQ_FRAMES = (
    "▁▃▅▂▆▃",
    "▂▅▃▆▄▂",
    "▃▂▆▄▂▅",
    "▅▄▂▃▇▃",
    "▂▆▄▅▂▄",
    "▄▂▅▃▆▂",
)


def create_app_icon(theme: ThemeTokens) -> QIcon:
    """Generates a crisp geometric tray & window icon matching the active theme."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    painter.setBrush(QColor(theme.void))
    painter.setPen(QColor(theme.accent))
    painter.drawRoundedRect(3, 3, 58, 58, 8, 8)

    painter.setPen(QColor(theme.accent_alt))
    painter.drawLine(10, 12, 18, 12)
    painter.drawLine(46, 52, 54, 52)

    painter.setBrush(QColor(theme.accent))
    painter.setPen(Qt.PenStyle.NoPen)
    triangle = QPolygonF([QPointF(24, 18), QPointF(24, 46), QPointF(48, 32)])
    painter.drawPolygon(triangle)
    painter.end()
    return QIcon(pixmap)


def _make_track_item(track: Track, position: int, is_active: bool = False) -> QListWidgetItem:
    item = QListWidgetItem()
    item.setData(ROLE_INDEX, position)
    item.setData(ROLE_TITLE, track.title)
    item.setData(ROLE_ARTIST, track.artist)
    item.setData(ROLE_DURATION, track.duration_str)
    item.setData(ROLE_IS_ACTIVE, is_active)
    item.setData(ROLE_UNAVAILABLE, track.unavailable)
    if track.unavailable:
        reason = track.unavailable_reason or "Video unavailable"
        item.setToolTip(f"{reason} — double-click to retry")
    return item


class MainWindow(QMainWindow):
    # Thread-safe background worker signals
    _search_done = Signal(list, str)
    _search_error = Signal(str)
    _url_import_done = Signal(str, list)
    _url_import_error = Signal(str)
    _ytdlp_update_done = Signal(str, bool)  # version, was_updated
    _ytdlp_update_error = Signal(str)

    def __init__(self, data_dir: Path, enable_hotkeys: bool = True) -> None:
        super().__init__()
        self.setWindowTitle("Lite YTM")
        self.resize(1020, 660)
        self.setMinimumSize(800, 540)

        # Core services
        self._data_dir = data_dir
        self.storage = Storage(data_dir / "player.db")
        saved_theme = self.storage.get_state("theme", DEFAULT_THEME_KEY)
        self._theme: ThemeTokens = get_theme(saved_theme if isinstance(saved_theme, str) else None)
        self._app_icon = create_app_icon(self._theme)
        self.setWindowIcon(self._app_icon)

        self.yt = YouTubeService(data_dir=data_dir)
        self.engine = MpvEngine(self)
        self.queue = QueueManager(self.engine, self.yt, self.storage, self)
        self.hotkeys = GlobalHotkeyManager(self)
        self._enable_hotkeys = enable_hotkeys
        self._bg_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ui-worker")

        # UI state
        self._search_results: list[Track] = []
        self._playlists: list[Playlist] = []
        self._selected_playlist_id: int | None = None
        self._selected_playlist_tracks: list[Track] = []
        self._is_seeking: bool = False
        self._duration_sec: float = 0.0
        self._muted: bool = False
        self._tray_notified: bool = False
        self._force_quit: bool = False
        self._cleaned_up: bool = False
        self._eq_step: int = 0
        self._current_status: str = "Idle"

        self._build_ui()
        self._build_tray()
        self._apply_theme(self._theme.key, save=False)
        self._bind_signals()
        self._setup_shortcuts()
        self._restore_window_layout()

        # Restore persisted playlists & last session
        self._refresh_playlists()
        self.queue.restore_session()
        self.volume_slider.setValue(self.queue.volume)
        self._sync_action_states()

        if self._enable_hotkeys:
            self.hotkeys.register(int(self.winId()))

        # Gently pre-warm search metadata client in background AFTER the window is visible
        QTimer.singleShot(300, self._start_warmup)

    # ── UI Construction ────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self._root_canvas = DotGridWidget(self._theme.void, self._theme.dot_color, self)
        self.setCentralWidget(self._root_canvas)
        main_layout = QVBoxLayout(self._root_canvas)
        main_layout.setContentsMargins(16, 12, 16, 12)
        main_layout.setSpacing(10)

        # 1) Minimalist Header Strip
        header_strip = QFrame()
        header_strip.setObjectName("headerStrip")
        hs_layout = QHBoxLayout(header_strip)
        hs_layout.setContentsMargins(12, 6, 10, 6)
        hs_layout.setSpacing(10)

        brand_lbl = QLabel("LITE.YTM")
        brand_lbl.setObjectName("brandTitle")
        meta_lbl = QLabel("Audio Core · No-Video · WASAPI")
        meta_lbl.setObjectName("brandSub")

        hs_layout.addWidget(brand_lbl)
        hs_layout.addWidget(meta_lbl)
        hs_layout.addStretch(1)

        skin_lbl = QLabel("Theme")
        skin_lbl.setObjectName("mutedLabel")
        self.theme_combo = QComboBox()
        self.theme_combo.setObjectName("themeCombo")
        self.theme_combo.setFixedWidth(148)
        for key, tok in THEMES.items():
            self.theme_combo.addItem(tok.label, key)
        idx = self.theme_combo.findData(self._theme.key)
        if idx >= 0:
            self.theme_combo.setCurrentIndex(idx)

        hs_layout.addWidget(skin_lbl)
        hs_layout.addWidget(self.theme_combo)

        self.update_engine_btn = QPushButton()
        self.update_engine_btn.setObjectName("iconButton")
        self.update_engine_btn.setIconSize(QSize(15, 15))
        self.update_engine_btn.setToolTip("Update yt-dlp engine")
        hs_layout.addWidget(self.update_engine_btn)

        main_layout.addWidget(header_strip)

        # 2) Search / URL Bar
        top_bar = QHBoxLayout()
        top_bar.setSpacing(8)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search YouTube Music or paste a track / playlist link…")
        self.search_input.setClearButtonEnabled(True)
        top_bar.addWidget(self.search_input, stretch=1)

        self.search_mode_combo = QComboBox()
        self.search_mode_combo.addItem("YT Music", "songs")
        self.search_mode_combo.addItem("YouTube", "videos")
        self.search_mode_combo.setFixedWidth(116)
        top_bar.addWidget(self.search_mode_combo)

        self.search_btn = QPushButton("Search")
        self.search_btn.setObjectName("accentButton")
        self.search_btn.setIconSize(QSize(14, 14))
        top_bar.addWidget(self.search_btn)

        main_layout.addLayout(top_bar)

        # 3) Main Split View: Playlists Sidebar + Tabs
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.setChildrenCollapsible(False)
        splitter = self.main_splitter

        # Left Sidebar: Playlists
        left_panel = QFrame()
        left_panel.setObjectName("sidePanel")
        left_panel.setMinimumWidth(220)
        left_panel.setMaximumWidth(300)
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(10, 10, 10, 10)
        left_layout.setSpacing(8)

        pl_head_row = QHBoxLayout()
        pl_head_row.setSpacing(4)
        pl_header = QLabel("Playlists")
        pl_header.setObjectName("sectionTitle")
        pl_head_row.addWidget(pl_header)
        pl_head_row.addStretch(1)

        self.new_pl_btn = QPushButton()
        self.new_pl_btn.setObjectName("iconButton")
        self.new_pl_btn.setToolTip("New playlist")
        self.new_pl_btn.setIconSize(QSize(15, 15))

        self.import_pl_btn = QPushButton()
        self.import_pl_btn.setObjectName("iconButton")
        self.import_pl_btn.setToolTip("Import YouTube playlist from URL")
        self.import_pl_btn.setIconSize(QSize(15, 15))

        pl_head_row.addWidget(self.new_pl_btn)
        pl_head_row.addWidget(self.import_pl_btn)
        left_layout.addLayout(pl_head_row)

        self.playlist_stack = QStackedWidget()
        self.playlist_list = QListWidget()
        self.playlist_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.playlist_empty_lbl = QLabel("No playlists yet\n\nCreate one or import a link above")
        self.playlist_empty_lbl.setObjectName("emptyState")
        self.playlist_empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.playlist_empty_lbl.setWordWrap(True)
        self.playlist_stack.addWidget(self.playlist_empty_lbl)
        self.playlist_stack.addWidget(self.playlist_list)
        left_layout.addWidget(self.playlist_stack, stretch=1)

        pl_foot_row = QHBoxLayout()
        pl_foot_row.setSpacing(4)
        self.rename_pl_btn = QPushButton("Rename")
        self.rename_pl_btn.setObjectName("ghostButton")
        self.rename_pl_btn.setIconSize(QSize(14, 14))
        self.delete_pl_btn = QPushButton("Delete")
        self.delete_pl_btn.setObjectName("ghostButton")
        self.delete_pl_btn.setIconSize(QSize(14, 14))
        pl_foot_row.addWidget(self.rename_pl_btn)
        pl_foot_row.addStretch(1)
        pl_foot_row.addWidget(self.delete_pl_btn)
        left_layout.addLayout(pl_foot_row)

        splitter.addWidget(left_panel)

        # Right Tabs: Queue / Search / Playlist
        self.tabs = QTabWidget()

        # Tab 0: Queue
        queue_tab = QWidget()
        q_layout = QVBoxLayout(queue_tab)
        q_layout.setContentsMargins(10, 10, 10, 10)
        q_layout.setSpacing(8)

        q_toolbar = QHBoxLayout()
        q_toolbar.setSpacing(4)
        self.q_up_btn = QPushButton()
        self.q_up_btn.setObjectName("iconButton")
        self.q_up_btn.setToolTip("Move up")
        self.q_up_btn.setIconSize(QSize(15, 15))

        self.q_down_btn = QPushButton()
        self.q_down_btn.setObjectName("iconButton")
        self.q_down_btn.setToolTip("Move down")
        self.q_down_btn.setIconSize(QSize(15, 15))

        self.q_remove_btn = QPushButton("Remove")
        self.q_remove_btn.setObjectName("ghostButton")
        self.q_remove_btn.setIconSize(QSize(14, 14))

        self.q_clear_btn = QPushButton("Clear")
        self.q_clear_btn.setObjectName("ghostButton")
        self.q_clear_btn.setIconSize(QSize(14, 14))

        self.q_clean_unavail_btn = QPushButton("Remove unavailable")
        self.q_clean_unavail_btn.setObjectName("warnButton")
        self.q_clean_unavail_btn.setIconSize(QSize(14, 14))
        self.q_clean_unavail_btn.setVisible(False)

        self.q_save_pl_btn = QPushButton("Save as playlist")
        self.q_save_pl_btn.setObjectName("ghostButton")
        self.q_save_pl_btn.setIconSize(QSize(14, 14))

        q_toolbar.addWidget(self.q_up_btn)
        q_toolbar.addWidget(self.q_down_btn)
        q_toolbar.addWidget(self.q_remove_btn)
        q_toolbar.addWidget(self.q_clear_btn)
        q_toolbar.addWidget(self.q_clean_unavail_btn)
        q_toolbar.addStretch(1)
        q_toolbar.addWidget(self.q_save_pl_btn)
        q_layout.addLayout(q_toolbar)

        self.queue_stack = QStackedWidget()
        self.queue_empty_lbl = QLabel(
            "Queue is empty\n\nSearch above, paste a YouTube link, or double-click a playlist\nDrag tracks to reorder"
        )
        self.queue_empty_lbl.setObjectName("emptyState")
        self.queue_empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.queue_empty_lbl.setWordWrap(True)

        self.queue_list = ReorderableListWidget()
        self.queue_delegate = TrackRowDelegate(self._theme, self.queue_list)
        self.queue_list.setItemDelegate(self.queue_delegate)
        self.queue_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        self.queue_stack.addWidget(self.queue_empty_lbl)
        self.queue_stack.addWidget(self.queue_list)
        q_layout.addWidget(self.queue_stack, stretch=1)

        self.tabs.addTab(queue_tab, "Queue")

        # Tab 1: Search
        search_tab = QWidget()
        s_layout = QVBoxLayout(search_tab)
        s_layout.setContentsMargins(10, 10, 10, 10)
        s_layout.setSpacing(8)

        self.search_status_label = QLabel("Search by title, artist, or paste any YouTube link")
        self.search_status_label.setObjectName("mutedLabel")
        s_layout.addWidget(self.search_status_label)

        self.search_tree = QTreeWidget()
        self.search_tree.setColumnCount(3)
        self.search_tree.setHeaderLabels(["Title", "Artist", "Duration"])
        self.search_tree.setRootIsDecorated(False)
        self.search_tree.setAlternatingRowColors(False)
        self.search_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header = self.search_tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.search_tree.setColumnWidth(1, 210)
        s_layout.addWidget(self.search_tree, stretch=1)

        s_actions = QHBoxLayout()
        s_actions.setSpacing(6)
        self.s_play_btn = QPushButton("Play")
        self.s_play_btn.setObjectName("accentButton")
        self.s_play_btn.setIconSize(QSize(13, 13))

        self.s_next_btn = QPushButton("Play next")
        self.s_next_btn.setObjectName("ghostButton")
        self.s_next_btn.setIconSize(QSize(14, 14))

        self.s_enqueue_btn = QPushButton("Add to queue")
        self.s_enqueue_btn.setObjectName("ghostButton")
        self.s_enqueue_btn.setIconSize(QSize(14, 14))

        self.s_add_pl_btn = QPushButton("Add to playlist")
        self.s_add_pl_btn.setObjectName("ghostButton")
        self.s_add_pl_btn.setIconSize(QSize(14, 14))

        self.s_enqueue_all_btn = QPushButton("Queue all")
        self.s_enqueue_all_btn.setObjectName("ghostButton")
        self.s_enqueue_all_btn.setIconSize(QSize(14, 14))

        s_actions.addWidget(self.s_play_btn)
        s_actions.addWidget(self.s_next_btn)
        s_actions.addWidget(self.s_enqueue_btn)
        s_actions.addWidget(self.s_add_pl_btn)
        s_actions.addStretch(1)
        s_actions.addWidget(self.s_enqueue_all_btn)
        s_layout.addLayout(s_actions)

        self.tabs.addTab(search_tab, "Search")

        # Tab 2: Selected Playlist
        pl_tab = QWidget()
        pt_layout = QVBoxLayout(pl_tab)
        pt_layout.setContentsMargins(10, 10, 10, 10)
        pt_layout.setSpacing(8)

        pt_header = QHBoxLayout()
        pt_header.setSpacing(6)
        self.pl_view_title = QLabel("Select a playlist")
        self.pl_view_title.setObjectName("trackTitle")
        pt_header.addWidget(self.pl_view_title, stretch=1)

        self.pl_play_all_btn = QPushButton("Play")
        self.pl_play_all_btn.setObjectName("accentButton")
        self.pl_play_all_btn.setIconSize(QSize(13, 13))

        self.pl_append_all_btn = QPushButton("Add to queue")
        self.pl_append_all_btn.setObjectName("ghostButton")
        self.pl_append_all_btn.setIconSize(QSize(14, 14))

        self.pl_up_btn = QPushButton()
        self.pl_up_btn.setObjectName("iconButton")
        self.pl_up_btn.setToolTip("Move up")
        self.pl_up_btn.setIconSize(QSize(15, 15))

        self.pl_down_btn = QPushButton()
        self.pl_down_btn.setObjectName("iconButton")
        self.pl_down_btn.setToolTip("Move down")
        self.pl_down_btn.setIconSize(QSize(15, 15))

        self.pl_del_track_btn = QPushButton()
        self.pl_del_track_btn.setObjectName("iconButton")
        self.pl_del_track_btn.setToolTip("Remove track")
        self.pl_del_track_btn.setIconSize(QSize(15, 15))

        self.pl_clean_unavail_btn = QPushButton("Remove unavailable")
        self.pl_clean_unavail_btn.setObjectName("warnButton")
        self.pl_clean_unavail_btn.setIconSize(QSize(14, 14))
        self.pl_clean_unavail_btn.setVisible(False)

        pt_header.addWidget(self.pl_play_all_btn)
        pt_header.addWidget(self.pl_append_all_btn)
        pt_header.addWidget(self.pl_up_btn)
        pt_header.addWidget(self.pl_down_btn)
        pt_header.addWidget(self.pl_del_track_btn)
        pt_header.addWidget(self.pl_clean_unavail_btn)
        pt_layout.addLayout(pt_header)

        self.pl_tracks_stack = QStackedWidget()
        self.pl_tracks_empty_lbl = QLabel("This playlist is empty\n\nAdd tracks from Search or save your current Queue")
        self.pl_tracks_empty_lbl.setObjectName("emptyState")
        self.pl_tracks_empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pl_tracks_empty_lbl.setWordWrap(True)

        self.pl_tracks_list = ReorderableListWidget()
        self.pl_delegate = TrackRowDelegate(self._theme, self.pl_tracks_list)
        self.pl_tracks_list.setItemDelegate(self.pl_delegate)
        self.pl_tracks_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        self.pl_tracks_stack.addWidget(self.pl_tracks_empty_lbl)
        self.pl_tracks_stack.addWidget(self.pl_tracks_list)
        pt_layout.addWidget(self.pl_tracks_stack, stretch=1)

        self.tabs.addTab(pl_tab, "Playlist")

        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([240, 740])
        main_layout.addWidget(splitter, stretch=1)

        # 4) Balanced 3-Zone Player Deck (Apple HIG / M3 Media Controls)
        player_bar = QFrame()
        player_bar.setObjectName("playerBar")
        pb_layout = QVBoxLayout(player_bar)
        pb_layout.setContentsMargins(14, 10, 14, 10)
        pb_layout.setSpacing(8)

        # Row 1: Full-width Seek Bar with tabular monospace timestamps
        seek_row = QHBoxLayout()
        seek_row.setSpacing(10)
        self.elapsed_label = QLabel("00:00")
        self.elapsed_label.setObjectName("monoTime")
        self.elapsed_label.setFixedWidth(44)
        self.seek_slider = SeekSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setRange(0, 0)
        self.duration_label = QLabel("--:--")
        self.duration_label.setObjectName("monoTime")
        self.duration_label.setFixedWidth(44)
        self.duration_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        seek_row.addWidget(self.elapsed_label)
        seek_row.addWidget(self.seek_slider, stretch=1)
        seek_row.addWidget(self.duration_label)
        pb_layout.addLayout(seek_row)

        # Row 2: Left (Track Info) | Center (Transport) | Right (EQ, Status, Volume, Tray)
        deck_row = QHBoxLayout()
        deck_row.setSpacing(12)

        # Left zone: 2-line track info
        left_info = QWidget()
        left_info.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        left_info.setMinimumWidth(180)
        li_layout = QVBoxLayout(left_info)
        li_layout.setContentsMargins(0, 0, 0, 0)
        li_layout.setSpacing(2)

        self.now_playing_label = ElidedLabel("Not playing")
        self.now_playing_label.setObjectName("trackTitle")
        self.now_playing_artist = ElidedLabel("Idle")
        self.now_playing_artist.setObjectName("mutedLabel")
        li_layout.addWidget(self.now_playing_label)
        li_layout.addWidget(self.now_playing_artist)
        deck_row.addWidget(left_info, stretch=1)

        # Center zone: Transport controls (no redundant Stop)
        transport = QHBoxLayout()
        transport.setSpacing(6)

        self.shuffle_btn = QPushButton()
        self.shuffle_btn.setObjectName("iconButton")
        self.shuffle_btn.setToolTip("Shuffle")
        self.shuffle_btn.setIconSize(QSize(16, 16))

        self.prev_btn = QPushButton()
        self.prev_btn.setObjectName("iconButton")
        self.prev_btn.setToolTip("Previous track")
        self.prev_btn.setIconSize(QSize(16, 16))

        self.play_btn = QPushButton()
        self.play_btn.setObjectName("playButton")
        self.play_btn.setToolTip("Play / Pause (Space)")
        self.play_btn.setIconSize(QSize(18, 18))

        self.next_btn = QPushButton()
        self.next_btn.setObjectName("iconButton")
        self.next_btn.setToolTip("Next track")
        self.next_btn.setIconSize(QSize(16, 16))

        self.repeat_btn = QPushButton()
        self.repeat_btn.setObjectName("iconButton")
        self.repeat_btn.setToolTip("Repeat: Off")
        self.repeat_btn.setIconSize(QSize(16, 16))

        transport.addWidget(self.shuffle_btn)
        transport.addWidget(self.prev_btn)
        transport.addWidget(self.play_btn)
        transport.addWidget(self.next_btn)
        transport.addWidget(self.repeat_btn)
        deck_row.addLayout(transport)

        # Right zone: ASCII EQ + compact Status + Volume + Tray
        right_zone = QWidget()
        right_zone.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        rz_layout = QHBoxLayout(right_zone)
        rz_layout.setContentsMargins(0, 0, 0, 0)
        rz_layout.setSpacing(8)
        rz_layout.addStretch(1)

        self.ascii_eq_label = QLabel("──────")
        self.ascii_eq_label.setObjectName("asciiEq")
        self.ascii_eq_label.setToolTip("Audio activity (pauses in tray for 0% GPU)")
        rz_layout.addWidget(self.ascii_eq_label)

        self.status_badge = QLabel("")
        self.status_badge.setObjectName("statusBadge")
        self.status_badge.setVisible(False)
        rz_layout.addWidget(self.status_badge)

        self.mute_btn = QPushButton()
        self.mute_btn.setObjectName("iconButton")
        self.mute_btn.setToolTip("Mute / Unmute")
        self.mute_btn.setIconSize(QSize(16, 16))

        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(75)
        self.volume_slider.setFixedWidth(100)

        self.volume_label = QLabel("75%")
        self.volume_label.setObjectName("monoTime")
        self.volume_label.setFixedWidth(34)

        self.tray_btn = QPushButton()
        self.tray_btn.setObjectName("iconButton")
        self.tray_btn.setToolTip("Minimize to tray (0% GPU while gaming)")
        self.tray_btn.setIconSize(QSize(16, 16))

        rz_layout.addWidget(self.mute_btn)
        rz_layout.addWidget(self.volume_slider)
        rz_layout.addWidget(self.volume_label)
        rz_layout.addWidget(self.tray_btn)
        deck_row.addWidget(right_zone, stretch=1)

        pb_layout.addLayout(deck_row)
        main_layout.addWidget(player_bar)

    def _refresh_icons(self) -> None:
        """Applies theme-tinted vector icons across every control."""
        t = self._theme
        soft = t.text_soft
        accent = t.accent
        accent_fg = t.accent_fg
        danger = t.danger

        # Search & primary actions
        self.search_btn.setIcon(glyph_icon("search", accent, 14))
        self.s_play_btn.setIcon(glyph_icon("play", accent, 13))
        self.pl_play_all_btn.setIcon(glyph_icon("play", accent, 13))

        # Sidebar
        self.new_pl_btn.setIcon(glyph_icon("plus", soft, 15))
        self.import_pl_btn.setIcon(glyph_icon("link", soft, 15))
        self.rename_pl_btn.setIcon(glyph_icon("edit", soft, 14))
        self.delete_pl_btn.setIcon(glyph_icon("trash", soft, 14))

        # Queue toolbar
        self.q_up_btn.setIcon(glyph_icon("up", soft, 15))
        self.q_down_btn.setIcon(glyph_icon("down", soft, 15))
        self.q_remove_btn.setIcon(glyph_icon("trash", soft, 14))
        self.q_clear_btn.setIcon(glyph_icon("clear", soft, 14))
        self.q_clean_unavail_btn.setIcon(glyph_icon("alert", danger, 14))
        self.q_save_pl_btn.setIcon(glyph_icon("save", soft, 14))

        # Search actions
        self.s_next_btn.setIcon(glyph_icon("play_next", soft, 14))
        self.s_enqueue_btn.setIcon(glyph_icon("queue_add", soft, 14))
        self.s_add_pl_btn.setIcon(glyph_icon("save", soft, 14))
        self.s_enqueue_all_btn.setIcon(glyph_icon("queue_add", soft, 14))

        # Playlist view actions
        self.pl_append_all_btn.setIcon(glyph_icon("queue_add", soft, 14))
        self.pl_up_btn.setIcon(glyph_icon("up", soft, 15))
        self.pl_down_btn.setIcon(glyph_icon("down", soft, 15))
        self.pl_del_track_btn.setIcon(glyph_icon("trash", soft, 15))
        self.pl_clean_unavail_btn.setIcon(glyph_icon("alert", danger, 14))

        # Transport deck & header
        self.update_engine_btn.setIcon(glyph_icon("refresh", soft, 15))
        self.prev_btn.setIcon(glyph_icon("prev", soft, 16))
        self.next_btn.setIcon(glyph_icon("next", soft, 16))
        self.tray_btn.setIcon(glyph_icon("tray", soft, 16))

        self._update_play_icon()
        self._update_mode_icons()
        self._update_volume_icon()

    def _update_play_icon(self) -> None:
        is_playing_active = self._current_status == "Playing"
        name = "pause" if is_playing_active else "play"
        self.play_btn.setIcon(glyph_icon(name, self._theme.accent_fg, 18))

    def _update_mode_icons(self) -> None:
        t = self._theme
        shuf = self.queue.shuffle
        rep = self.queue.repeat_mode

        self.shuffle_btn.setIcon(glyph_icon("shuffle", t.accent if shuf else t.text_muted, 16))
        self.shuffle_btn.setProperty("active", shuf)
        self.shuffle_btn.style().unpolish(self.shuffle_btn)
        self.shuffle_btn.style().polish(self.shuffle_btn)
        self.shuffle_btn.setToolTip("Shuffle: On" if shuf else "Shuffle: Off")

        rep_icon = "repeat_one" if rep == RepeatMode.ONE else "repeat"
        rep_active = rep != RepeatMode.OFF
        self.repeat_btn.setIcon(glyph_icon(rep_icon, t.accent if rep_active else t.text_muted, 16))
        self.repeat_btn.setProperty("active", rep_active)
        self.repeat_btn.style().unpolish(self.repeat_btn)
        self.repeat_btn.style().polish(self.repeat_btn)
        rep_tips = {
            RepeatMode.OFF: "Repeat: Off",
            RepeatMode.ALL: "Repeat: All",
            RepeatMode.ONE: "Repeat: One track",
        }
        self.repeat_btn.setToolTip(rep_tips[rep])

    def _update_volume_icon(self) -> None:
        t = self._theme
        is_muted = self._muted or self.volume_slider.value() == 0
        self.mute_btn.setIcon(glyph_icon("mute" if is_muted else "volume", t.accent if self._muted else t.text_soft, 16))
        self.mute_btn.setProperty("active", self._muted)
        self.mute_btn.style().unpolish(self.mute_btn)
        self.mute_btn.style().polish(self.mute_btn)

    def _build_tray(self) -> None:
        self.tray_icon = QSystemTrayIcon(self._app_icon, self)
        self.tray_icon.setToolTip("Lite YTM")

        tray_menu = QMenu(self)
        act_show = QAction("Open Lite YTM", self)
        act_show.triggered.connect(self._restore_from_tray)
        tray_menu.addAction(act_show)
        tray_menu.addSeparator()

        act_play = QAction("Play / Pause", self)
        act_play.triggered.connect(self.queue.toggle_play_pause)
        tray_menu.addAction(act_play)

        act_prev = QAction("Previous", self)
        act_prev.triggered.connect(self.queue.prev_track)
        tray_menu.addAction(act_prev)

        act_next = QAction("Next", self)
        act_next.triggered.connect(lambda: self.queue.next_track(auto=False))
        tray_menu.addAction(act_next)

        tray_menu.addSeparator()
        act_update = QAction("Update yt-dlp engine", self)
        act_update.triggered.connect(self._on_update_ytdlp_clicked)
        tray_menu.addAction(act_update)

        tray_menu.addSeparator()
        act_quit = QAction("Quit", self)
        act_quit.triggered.connect(self._quit_completely)
        tray_menu.addAction(act_quit)

        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.show()

    def _setup_shortcuts(self) -> None:
        sc_space = QShortcut(QKeySequence(Qt.Key.Key_Space), self)
        sc_space.activated.connect(self._shortcut_play_pause)

        sc_left = QShortcut(QKeySequence(Qt.Key.Key_Left), self)
        sc_left.activated.connect(lambda: self._shortcut_seek(-5))

        sc_right = QShortcut(QKeySequence(Qt.Key.Key_Right), self)
        sc_right.activated.connect(lambda: self._shortcut_seek(5))

    def _shortcut_play_pause(self) -> None:
        if self.search_input.hasFocus():
            return
        self.queue.toggle_play_pause()

    def _shortcut_seek(self, delta: int) -> None:
        if self.search_input.hasFocus():
            return
        if self.queue.is_playing:
            self.engine.seek_relative(delta)

    # ── Signal Wiring ──────────────────────────────────────────────────────

    def _bind_signals(self) -> None:
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        self.update_engine_btn.clicked.connect(self._on_update_ytdlp_clicked)
        self._ytdlp_update_done.connect(self._on_ytdlp_update_done)
        self._ytdlp_update_error.connect(self._on_ytdlp_update_error)

        # Search
        self.search_input.returnPressed.connect(self._on_search_triggered)
        self.search_btn.clicked.connect(self._on_search_triggered)
        self._search_done.connect(self._on_search_done)
        self._search_error.connect(self._on_search_error)
        self._url_import_done.connect(self._on_url_import_done)
        self._url_import_error.connect(self._on_url_import_error)

        # Search tab actions
        self.search_tree.itemDoubleClicked.connect(lambda *_: self._play_selected_search_track())
        self.search_tree.currentItemChanged.connect(lambda *_: self._sync_action_states())
        self.search_tree.customContextMenuRequested.connect(self._show_search_context_menu)
        self.s_play_btn.clicked.connect(self._play_selected_search_track)
        self.s_next_btn.clicked.connect(self._enqueue_next_selected_search_track)
        self.s_enqueue_btn.clicked.connect(self._enqueue_selected_search_track)
        self.s_add_pl_btn.clicked.connect(self._add_selected_search_track_to_playlist)
        self.s_enqueue_all_btn.clicked.connect(self._enqueue_all_search_results)

        # Queue tab actions
        self.queue_list.item_moved.connect(self.queue.move_item)
        self.queue_list.delete_pressed.connect(self.queue.remove_item)
        self.queue_list.enter_pressed.connect(self.queue.play_index)
        self.queue_list.currentRowChanged.connect(lambda *_: self._sync_action_states())
        self.queue_list.itemDoubleClicked.connect(lambda item: self.queue.play_index(self.queue_list.row(item)))
        self.queue_list.customContextMenuRequested.connect(self._show_queue_context_menu)
        self.q_up_btn.clicked.connect(self._move_queue_selected_up)
        self.q_down_btn.clicked.connect(self._move_queue_selected_down)
        self.q_remove_btn.clicked.connect(self._remove_queue_selected)
        self.q_clean_unavail_btn.clicked.connect(self._remove_unavailable_from_queue)
        self.q_clear_btn.clicked.connect(self._clear_queue_confirm)
        self.q_save_pl_btn.clicked.connect(self._save_queue_as_playlist)

        # Playlists sidebar
        self.new_pl_btn.clicked.connect(self._create_playlist_dialog)
        self.import_pl_btn.clicked.connect(self._import_playlist_url_dialog)
        self.rename_pl_btn.clicked.connect(self._rename_selected_playlist)
        self.delete_pl_btn.clicked.connect(self._delete_selected_playlist)
        self.playlist_list.currentRowChanged.connect(lambda *_: self._sync_action_states())
        self.playlist_list.itemClicked.connect(self._on_playlist_clicked)
        self.playlist_list.itemDoubleClicked.connect(self._on_playlist_double_clicked)
        self.playlist_list.customContextMenuRequested.connect(self._show_playlist_sidebar_menu)

        # Playlist view tab
        self.pl_play_all_btn.clicked.connect(lambda: self._launch_selected_playlist(replace=True))
        self.pl_append_all_btn.clicked.connect(lambda: self._launch_selected_playlist(replace=False))
        self.pl_up_btn.clicked.connect(self._move_playlist_track_up)
        self.pl_down_btn.clicked.connect(self._move_playlist_track_down)
        self.pl_del_track_btn.clicked.connect(self._remove_playlist_track)
        self.pl_clean_unavail_btn.clicked.connect(self._remove_unavailable_from_playlist)
        self.pl_tracks_list.item_moved.connect(self._on_playlist_track_drag_moved)
        self.pl_tracks_list.delete_pressed.connect(lambda _row: self._remove_playlist_track())
        self.pl_tracks_list.enter_pressed.connect(self._play_playlist_from_index)
        self.pl_tracks_list.currentRowChanged.connect(lambda *_: self._sync_action_states())
        self.pl_tracks_list.itemDoubleClicked.connect(
            lambda item: self._play_playlist_from_index(self.pl_tracks_list.row(item))
        )
        self.pl_tracks_list.customContextMenuRequested.connect(self._show_playlist_track_menu)

        # Global hotkeys (work while minimized to tray & in games)
        self.hotkeys.play_pause_pressed.connect(self.queue.toggle_play_pause)
        self.hotkeys.next_pressed.connect(lambda: self.queue.next_track(auto=False))
        self.hotkeys.prev_pressed.connect(self.queue.prev_track)
        self.hotkeys.volume_up_pressed.connect(lambda: self.adjust_volume(5))
        self.hotkeys.volume_down_pressed.connect(lambda: self.adjust_volume(-5))

        # Player bar controls
        self.play_btn.clicked.connect(self.queue.toggle_play_pause)
        self.prev_btn.clicked.connect(self.queue.prev_track)
        self.next_btn.clicked.connect(lambda: self.queue.next_track(auto=False))
        self.shuffle_btn.clicked.connect(self.queue.toggle_shuffle)
        self.repeat_btn.clicked.connect(self.queue.cycle_repeat)

        self.seek_slider.sliderPressed.connect(self._on_seek_start)
        self.seek_slider.sliderMoved.connect(self._on_seek_drag)
        self.seek_slider.sliderReleased.connect(self._on_seek_end)
        self.seek_slider.clicked_value.connect(self._on_seek_click)

        self.volume_slider.valueChanged.connect(self._on_volume_changed)
        self.mute_btn.clicked.connect(self._on_mute_toggled)
        self.tray_btn.clicked.connect(self._hide_to_tray)

        # Core -> UI updates
        self.queue.queue_changed.connect(self._render_queue)
        self.queue.playlists_updated.connect(self._refresh_playlists)
        self.queue.current_track_changed.connect(self._on_current_track_changed)
        self.queue.state_changed.connect(self._on_state_changed)
        self.queue.playback_error.connect(self._on_playback_error)
        self.queue.modes_changed.connect(self._on_modes_changed)

        self.engine.position_changed.connect(self._on_position_changed)
        self.engine.duration_changed.connect(self._on_duration_changed)

    # ── Status Helper ──────────────────────────────────────────────────────

    def _set_badge(self, text: str, tooltip: str = "") -> None:
        clean = text.strip()
        if not clean or clean == "Playing":
            self.status_badge.setVisible(False)
            self.status_badge.setText("")
            self.status_badge.setToolTip("")
            return
        short = clean if len(clean) <= 44 else clean[:41] + "…"
        self.status_badge.setText(short)
        self.status_badge.setToolTip(tooltip or clean)
        self.status_badge.setVisible(True)

    # ── Search & URL Handling ──────────────────────────────────────────────

    def _on_search_triggered(self) -> None:
        query = self.search_input.text().strip()
        if not query:
            return
        mode = str(self.search_mode_combo.currentData())
        self.search_btn.setEnabled(False)
        self.tabs.setCurrentIndex(1)
        self.search_status_label.setText(f"Searching “{query}”…")
        self._bg_executor.submit(self._search_worker, query, mode)

    def _search_worker(self, query: str, mode: str) -> None:
        try:
            if self.yt.is_url(query):
                pl_title, tracks = self.yt.extract_from_url(query)
                if not tracks:
                    self._search_error.emit("No playable audio found at that link")
                    return
                if pl_title:
                    msg = f"Loaded playlist “{pl_title}” · {len(tracks)} tracks"
                else:
                    msg = f"Loaded from link · {tracks[0].title}"
                self._search_done.emit(tracks, msg)
            else:
                tracks = self.yt.search(query, mode=mode, limit=25)
                msg = f"{len(tracks)} results" if tracks else "No results found"
                self._search_done.emit(tracks, msg)
        except Exception as exc:
            self._search_error.emit(str(exc))

    def _on_search_done(self, tracks: list[Track], message: str) -> None:
        self.search_btn.setEnabled(True)
        self._search_results = tracks
        self.search_status_label.setText(message)
        self.search_tree.clear()

        for track in tracks:
            item = QTreeWidgetItem([track.title, track.artist, track.duration_str])
            item.setTextAlignment(2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.search_tree.addTopLevelItem(item)

        if tracks:
            self.search_tree.setCurrentItem(self.search_tree.topLevelItem(0))
        self._sync_action_states()

    def _on_search_error(self, error: str) -> None:
        self.search_btn.setEnabled(True)
        self.search_status_label.setText(f"Search failed · {error}")

    def _selected_search_track(self) -> Track | None:
        item = self.search_tree.currentItem()
        if item is None:
            return None
        idx = self.search_tree.indexOfTopLevelItem(item)
        if 0 <= idx < len(self._search_results):
            return self._search_results[idx]
        return None

    def _play_selected_search_track(self) -> None:
        track = self._selected_search_track()
        if track:
            self.queue.play_track_now(track)

    def _enqueue_next_selected_search_track(self) -> None:
        track = self._selected_search_track()
        if track:
            self.queue.enqueue_next(track)
            self._set_badge("Playing next")

    def _enqueue_selected_search_track(self) -> None:
        track = self._selected_search_track()
        if track:
            self.queue.enqueue(track, auto_play_if_empty=False)
            self._set_badge("Added to queue")

    def _enqueue_all_search_results(self) -> None:
        if not self._search_results:
            return
        self.queue.enqueue_many(self._search_results, replace=False, start_playing=False)
        self.tabs.setCurrentIndex(0)

    def _add_selected_search_track_to_playlist(self) -> None:
        track = self._selected_search_track()
        if track:
            self._prompt_add_tracks_to_playlist([track])

    def _show_search_context_menu(self, pos: QPoint) -> None:
        track = self._selected_search_track()
        if not track:
            return
        menu = QMenu(self)
        menu.addAction("Play now", self._play_selected_search_track)
        menu.addAction("Play next", self._enqueue_next_selected_search_track)
        menu.addAction("Add to queue", self._enqueue_selected_search_track)
        menu.addSeparator()
        menu.addAction("Add to playlist…", self._add_selected_search_track_to_playlist)
        menu.exec(self.search_tree.viewport().mapToGlobal(pos))

    # ── Queue UI ───────────────────────────────────────────────────────────

    def _render_queue(self) -> None:
        items = self.queue.items
        cur_idx = self.queue.current_index
        prev_selected = self.queue_list.currentRow()

        self.queue_list.blockSignals(True)
        self.queue_list.clear()

        unavail_count = 0
        for i, track in enumerate(items):
            if track.unavailable:
                unavail_count += 1
            self.queue_list.addItem(_make_track_item(track, i + 1, is_active=(i == cur_idx)))

        if 0 <= prev_selected < len(items):
            self.queue_list.setCurrentRow(prev_selected)
        elif 0 <= cur_idx < len(items):
            self.queue_list.setCurrentRow(cur_idx)

        self.queue_list.blockSignals(False)
        self.queue_stack.setCurrentIndex(1 if items else 0)
        self.q_clean_unavail_btn.setVisible(unavail_count > 0)

        if not items:
            tab_title = "Queue"
        elif unavail_count > 0:
            tab_title = f"Queue ({len(items)} · !{unavail_count})"
        else:
            tab_title = f"Queue ({len(items)})"
        self.tabs.setTabText(0, tab_title)
        self._sync_action_states()

    def _remove_unavailable_from_queue(self) -> None:
        removed = self.queue.remove_unavailable_items()
        if removed > 0:
            self._set_badge(f"Removed {removed} unavailable")

    def _move_queue_selected_up(self) -> None:
        row = self.queue_list.currentRow()
        if row > 0:
            self.queue.move_item(row, row - 1)
            self.queue_list.setCurrentRow(row - 1)

    def _move_queue_selected_down(self) -> None:
        row = self.queue_list.currentRow()
        if 0 <= row < len(self.queue.items) - 1:
            self.queue.move_item(row, row + 1)
            self.queue_list.setCurrentRow(row + 1)

    def _remove_queue_selected(self) -> None:
        row = self.queue_list.currentRow()
        if row >= 0:
            self.queue.remove_item(row)

    def _clear_queue_confirm(self) -> None:
        if not self.queue.items:
            return
        reply = QMessageBox.question(
            self,
            "Clear queue",
            "Remove all tracks from the current queue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.queue.clear_queue()

    def _save_queue_as_playlist(self) -> None:
        tracks = self.queue.items
        if not tracks:
            self._set_badge("Queue is empty")
            return
        name, ok = QInputDialog.getText(self, "Save queue", "Playlist name:")
        if not ok or not name.strip():
            return
        try:
            pl = self.storage.create_playlist(name)
            self.storage.add_tracks_to_playlist(pl.id, tracks)
            self._refresh_playlists(select_id=pl.id)
            self._set_badge(f"Saved “{pl.name}”")
        except sqlite3.IntegrityError:
            QMessageBox.warning(self, "Duplicate name", "A playlist with that name already exists")

    def _show_queue_context_menu(self, pos: QPoint) -> None:
        row = self.queue_list.currentRow()
        items = self.queue.items
        if not (0 <= row < len(items)):
            return
        track = items[row]
        menu = QMenu(self)
        menu.addAction("Play", lambda: self.queue.play_index(row))
        menu.addAction("Add to playlist…", lambda: self._prompt_add_tracks_to_playlist([track]))
        menu.addSeparator()
        menu.addAction("Move up", self._move_queue_selected_up)
        menu.addAction("Move down", self._move_queue_selected_down)
        menu.addSeparator()
        menu.addAction("Remove from queue", self._remove_queue_selected)
        menu.exec(self.queue_list.viewport().mapToGlobal(pos))

    # ── Playlists Sidebar & View ───────────────────────────────────────────

    def _refresh_playlists(self, select_id: int | None = None) -> None:
        target_id = select_id if select_id is not None else self._selected_playlist_id
        self._playlists = self.storage.list_playlists()
        self.playlist_list.clear()

        selected_row = -1
        for i, pl in enumerate(self._playlists):
            if pl.unavailable_count > 0:
                label = f"{pl.name}  ({pl.track_count} · !{pl.unavailable_count})"
            else:
                label = f"{pl.name}  ({pl.track_count})"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, pl.id)
            self.playlist_list.addItem(item)
            if pl.id == target_id:
                selected_row = i

        self.playlist_stack.setCurrentIndex(1 if self._playlists else 0)

        if selected_row >= 0:
            self.playlist_list.setCurrentRow(selected_row)
            self._load_playlist_view(self._playlists[selected_row].id)
        else:
            self._selected_playlist_id = None
            self.pl_view_title.setText("Select a playlist" if self._playlists else "No playlists")
            self.pl_tracks_list.clear()
            self.pl_tracks_stack.setCurrentIndex(0)
            self.pl_clean_unavail_btn.setVisible(False)
            self._selected_playlist_tracks = []
        self._sync_action_states()

    def _load_playlist_view(self, playlist_id: int) -> None:
        self._selected_playlist_id = playlist_id
        pl = next((p for p in self._playlists if p.id == playlist_id), None)
        tracks = self.storage.get_playlist_tracks(playlist_id)
        self._selected_playlist_tracks = tracks

        title = pl.name if pl else "Playlist"
        unavail_count = sum(1 for t in tracks if t.unavailable)
        if unavail_count > 0:
            self.pl_view_title.setText(f"{title}  ·  {len(tracks)} tracks (!{unavail_count} unavailable)")
        else:
            self.pl_view_title.setText(f"{title}  ·  {len(tracks)} tracks")
        self.pl_clean_unavail_btn.setVisible(unavail_count > 0)

        self.pl_tracks_list.clear()
        for i, track in enumerate(tracks):
            self.pl_tracks_list.addItem(_make_track_item(track, i + 1, is_active=False))
        self.pl_tracks_stack.setCurrentIndex(1 if tracks else 0)
        self._sync_action_states()

    def _remove_unavailable_from_playlist(self) -> None:
        if self._selected_playlist_id is None:
            return
        removed = self.storage.remove_unavailable_from_playlist(self._selected_playlist_id)
        if removed > 0:
            self._refresh_playlists(select_id=self._selected_playlist_id)
            self._set_badge(f"Removed {removed} unavailable")

    def _on_playlist_clicked(self, item: QListWidgetItem) -> None:
        pid = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(pid, int):
            self._load_playlist_view(pid)
            self.tabs.setCurrentIndex(2)

    def _on_playlist_double_clicked(self, item: QListWidgetItem) -> None:
        pid = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(pid, int):
            self._load_playlist_view(pid)
            self._launch_selected_playlist(replace=True)

    def _launch_selected_playlist(self, replace: bool = True) -> None:
        if self._selected_playlist_id is None:
            return
        tracks = self.storage.get_playlist_tracks(self._selected_playlist_id)
        if not tracks:
            self._set_badge("Playlist is empty")
            return
        self.queue.enqueue_many(tracks, replace=replace, start_playing=True)
        self.tabs.setCurrentIndex(0)

    def _play_playlist_from_index(self, idx: int) -> None:
        if not (0 <= idx < len(self._selected_playlist_tracks)):
            return
        self.queue.enqueue_many(self._selected_playlist_tracks, replace=True, start_playing=False)
        self.queue.play_index(idx)
        self.tabs.setCurrentIndex(0)

    def _create_playlist_dialog(self) -> None:
        name, ok = QInputDialog.getText(self, "New playlist", "Playlist name:")
        if not ok or not name.strip():
            return
        try:
            pl = self.storage.create_playlist(name)
            self._refresh_playlists(select_id=pl.id)
        except sqlite3.IntegrityError:
            QMessageBox.warning(self, "Duplicate name", "A playlist with that name already exists")

    def _import_playlist_url_dialog(self) -> None:
        url, ok = QInputDialog.getText(
            self,
            "Import playlist",
            "Paste a YouTube or YouTube Music playlist URL:",
        )
        if not ok or not url.strip():
            return
        self.import_pl_btn.setEnabled(False)
        self._set_badge("Importing playlist…")
        self._bg_executor.submit(self._import_url_worker, url.strip())

    def _import_url_worker(self, url: str) -> None:
        try:
            pl_title, tracks = self.yt.extract_from_url(url, allow_playlist=True)
            if not tracks:
                self._url_import_error.emit("Couldn't find tracks at that URL")
                return
            self._url_import_done.emit(pl_title or "Imported Playlist", tracks)
        except Exception as exc:
            self._url_import_error.emit(str(exc))

    def _on_url_import_done(self, base_name: str, tracks: list[Track]) -> None:
        self.import_pl_btn.setEnabled(True)
        name = base_name
        suffix = 2
        existing_names = {p.name.lower() for p in self.storage.list_playlists()}
        while name.lower() in existing_names:
            name = f"{base_name} ({suffix})"
            suffix += 1
        pl = self.storage.create_playlist(name)
        self.storage.add_tracks_to_playlist(pl.id, tracks)
        self._refresh_playlists(select_id=pl.id)
        self.tabs.setCurrentIndex(2)
        self._set_badge(f"Imported {len(tracks)} tracks")

    def _on_url_import_error(self, error: str) -> None:
        self.import_pl_btn.setEnabled(True)
        self._set_badge("Import failed", error)

    def _rename_selected_playlist(self) -> None:
        if self._selected_playlist_id is None:
            return
        pl = next((p for p in self._playlists if p.id == self._selected_playlist_id), None)
        if not pl:
            return
        new_name, ok = QInputDialog.getText(self, "Rename playlist", "New name:", text=pl.name)
        if not ok or not new_name.strip() or new_name.strip() == pl.name:
            return
        try:
            self.storage.rename_playlist(pl.id, new_name)
            self._refresh_playlists(select_id=pl.id)
        except sqlite3.IntegrityError:
            QMessageBox.warning(self, "Duplicate name", "A playlist with that name already exists")

    def _delete_selected_playlist(self) -> None:
        if self._selected_playlist_id is None:
            return
        pl = next((p for p in self._playlists if p.id == self._selected_playlist_id), None)
        if not pl:
            return
        reply = QMessageBox.question(
            self,
            "Delete playlist",
            f"Delete “{pl.name}”?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.storage.delete_playlist(pl.id)
            self._selected_playlist_id = None
            self._refresh_playlists()

    def _on_playlist_track_drag_moved(self, from_idx: int, to_idx: int) -> None:
        if self._selected_playlist_id is None:
            return
        self.storage.move_track_in_playlist(self._selected_playlist_id, from_idx, to_idx)
        self._load_playlist_view(self._selected_playlist_id)
        self.pl_tracks_list.setCurrentRow(to_idx)

    def _move_playlist_track_up(self) -> None:
        row = self.pl_tracks_list.currentRow()
        if self._selected_playlist_id is not None and row > 0:
            self.storage.move_track_in_playlist(self._selected_playlist_id, row, row - 1)
            self._load_playlist_view(self._selected_playlist_id)
            self.pl_tracks_list.setCurrentRow(row - 1)

    def _move_playlist_track_down(self) -> None:
        row = self.pl_tracks_list.currentRow()
        if self._selected_playlist_id is not None and 0 <= row < len(self._selected_playlist_tracks) - 1:
            self.storage.move_track_in_playlist(self._selected_playlist_id, row, row + 1)
            self._load_playlist_view(self._selected_playlist_id)
            self.pl_tracks_list.setCurrentRow(row + 1)

    def _remove_playlist_track(self) -> None:
        row = self.pl_tracks_list.currentRow()
        if self._selected_playlist_id is not None and row >= 0:
            self.storage.remove_track_from_playlist(self._selected_playlist_id, row)
            self._refresh_playlists(select_id=self._selected_playlist_id)

    def _show_playlist_sidebar_menu(self, pos: QPoint) -> None:
        item = self.playlist_list.itemAt(pos)
        if not item:
            return
        self.playlist_list.setCurrentItem(item)
        pid = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(pid, int):
            self._load_playlist_view(pid)
        menu = QMenu(self)
        menu.addAction("Play (replace queue)", lambda: self._launch_selected_playlist(replace=True))
        menu.addAction("Add to queue", lambda: self._launch_selected_playlist(replace=False))
        menu.addSeparator()
        menu.addAction("Rename", self._rename_selected_playlist)
        menu.addAction("Delete", self._delete_selected_playlist)
        menu.exec(self.playlist_list.viewport().mapToGlobal(pos))

    def _show_playlist_track_menu(self, pos: QPoint) -> None:
        row = self.pl_tracks_list.currentRow()
        if not (0 <= row < len(self._selected_playlist_tracks)):
            return
        track = self._selected_playlist_tracks[row]
        menu = QMenu(self)
        menu.addAction("Play from here", lambda: self._play_playlist_from_index(row))
        menu.addAction("Play next", lambda: self.queue.enqueue_next(track))
        menu.addAction("Add to queue", lambda: self.queue.enqueue(track))
        menu.addSeparator()
        menu.addAction("Remove from playlist", self._remove_playlist_track)
        menu.exec(self.pl_tracks_list.viewport().mapToGlobal(pos))

    def _prompt_add_tracks_to_playlist(self, tracks: list[Track]) -> None:
        playlists = self.storage.list_playlists()
        choices = ["Create new playlist…"] + [p.name for p in playlists]
        choice, ok = QInputDialog.getItem(
            self,
            "Add to playlist",
            "Choose a playlist:",
            choices,
            0 if not playlists else 1,
            False,
        )
        if not ok:
            return
        if choice == choices[0]:
            name, ok2 = QInputDialog.getText(self, "New playlist", "Playlist name:")
            if not ok2 or not name.strip():
                return
            try:
                pl = self.storage.create_playlist(name)
            except sqlite3.IntegrityError:
                QMessageBox.warning(self, "Duplicate name", "A playlist with that name already exists")
                return
            target_id = pl.id
        else:
            pl = next((p for p in playlists if p.name == choice), None)
            if not pl:
                return
            target_id = pl.id

        self.storage.add_tracks_to_playlist(target_id, tracks)
        self._refresh_playlists(select_id=target_id)
        self._set_badge("Added to playlist")

    # ── yt-dlp Engine Updater ──────────────────────────────────────────────

    def _on_update_ytdlp_clicked(self) -> None:
        self.update_engine_btn.setEnabled(False)
        self._set_badge("Updating yt-dlp…")
        self._bg_executor.submit(self._ytdlp_update_worker)

    def _ytdlp_update_worker(self) -> None:
        try:
            version, updated, _path = update_ytdlp_binary(data_dir=self._data_dir)
            self._ytdlp_update_done.emit(version, updated)
        except Exception as exc:
            self._ytdlp_update_error.emit(str(exc))

    def _on_ytdlp_update_done(self, version: str, was_updated: bool) -> None:
        self.update_engine_btn.setEnabled(True)
        self.update_engine_btn.setToolTip(f"Update yt-dlp engine (current: {version})")
        if was_updated:
            self.yt.clear_cache()
            self._set_badge(f"yt-dlp updated ({version})")
        else:
            self._set_badge(f"yt-dlp up to date ({version})")

    def _on_ytdlp_update_error(self, error: str) -> None:
        self.update_engine_btn.setEnabled(True)
        self._set_badge("yt-dlp update failed", error)

    # ── Theme Switching ────────────────────────────────────────────────────

    def _on_theme_changed(self, _index: int) -> None:
        key = str(self.theme_combo.currentData() or DEFAULT_THEME_KEY)
        self._apply_theme(key, save=True)

    def _apply_theme(self, key: str, save: bool = True) -> None:
        self._theme = get_theme(key)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(self._theme))
        self._root_canvas.set_colors(self._theme.void, self._theme.dot_color)
        self.queue_delegate.set_theme(self._theme)
        self.pl_delegate.set_theme(self._theme)
        self._app_icon = create_app_icon(self._theme)
        self.setWindowIcon(self._app_icon)
        if hasattr(self, "tray_icon"):
            self.tray_icon.setIcon(self._app_icon)
        self._refresh_icons()
        if save:
            self.storage.set_state("theme", self._theme.key)
        self.queue_list.viewport().update()
        self.pl_tracks_list.viewport().update()

    # ── Playback & Slider Sync ─────────────────────────────────────────────

    def _on_current_track_changed(self, track: Track | None, _index: int) -> None:
        if track is None:
            self.now_playing_label.setText("Not playing")
            self.now_playing_artist.setText("Idle")
            self.tray_icon.setToolTip("Lite YTM")
            self.elapsed_label.setText("00:00")
            self.duration_label.setText("--:--")
            self.seek_slider.setRange(0, 0)
            self._duration_sec = 0.0
            return

        self.now_playing_label.setText(track.title)
        self.now_playing_label.setToolTip(track.title)
        self.now_playing_artist.setText(track.artist)
        self.tray_icon.setToolTip(f"Lite YTM\n{track.title} — {track.artist}")
        if track.duration > 0:
            self._duration_sec = float(track.duration)
            self.seek_slider.setRange(0, track.duration)
            self.duration_label.setText(format_duration(track.duration))
        else:
            self._duration_sec = 0.0
            self.seek_slider.setRange(0, 0)
            self.duration_label.setText("--:--")
        self.elapsed_label.setText("00:00")
        self.seek_slider.setValue(0)

    def _on_state_changed(self, status: str) -> None:
        self._current_status = status
        self._update_play_icon()
        if status == "Playing":
            self._set_badge("")
            self.ascii_eq_label.setText(_ASCII_EQ_FRAMES[self._eq_step])
        else:
            self.ascii_eq_label.setText("──────")
            self._set_badge("" if status == "Idle" else status)

    def _on_playback_error(self, message: str) -> None:
        # Non-blocking status update (never interrupts full-screen games)
        self._set_badge(message, tooltip=message)

    def _on_modes_changed(self, _shuffle: bool, _repeat: RepeatMode) -> None:
        self._update_mode_icons()

    def _on_position_changed(self, pos: float) -> None:
        if self.isVisible() and self.queue.is_playing and not self.queue.is_paused:
            self._eq_step = (self._eq_step + 1) % len(_ASCII_EQ_FRAMES)
            self.ascii_eq_label.setText(_ASCII_EQ_FRAMES[self._eq_step])
        if self._is_seeking:
            return
        self.elapsed_label.setText(format_duration(pos))
        if self._duration_sec > 0:
            self.seek_slider.blockSignals(True)
            self.seek_slider.setValue(int(pos))
            self.seek_slider.blockSignals(False)

    def _on_duration_changed(self, duration: float) -> None:
        if duration > 0:
            self._duration_sec = duration
            self.seek_slider.setRange(0, int(duration))
            self.duration_label.setText(format_duration(duration))

    def _on_seek_start(self) -> None:
        self._is_seeking = True

    def _on_seek_drag(self, value: int) -> None:
        self.elapsed_label.setText(format_duration(value))

    def _on_seek_end(self) -> None:
        self._is_seeking = False
        self.queue.seek(float(self.seek_slider.value()))

    def _on_seek_click(self, value: int) -> None:
        self.elapsed_label.setText(format_duration(value))
        self.queue.seek(float(value))

    def _on_volume_changed(self, value: int) -> None:
        self.volume_label.setText(f"{value}%")
        self.queue.set_volume(value)
        self._update_volume_icon()

    def _on_mute_toggled(self) -> None:
        self._muted = not self._muted
        self.queue.set_mute(self._muted)
        self._update_volume_icon()

    def _sync_action_states(self) -> None:
        """Keeps button enabled/disabled states strictly aligned with current selections (Apple HIG)."""
        # Sidebar playlist actions
        has_pl_sel = self._selected_playlist_id is not None
        self.rename_pl_btn.setEnabled(has_pl_sel)
        self.delete_pl_btn.setEnabled(has_pl_sel)

        # Queue actions
        q_count = len(self.queue.items)
        q_row = self.queue_list.currentRow()
        self.q_up_btn.setEnabled(q_row > 0)
        self.q_down_btn.setEnabled(0 <= q_row < q_count - 1)
        self.q_remove_btn.setEnabled(0 <= q_row < q_count)
        self.q_clear_btn.setEnabled(q_count > 0)
        self.q_save_pl_btn.setEnabled(q_count > 0)

        # Search actions
        s_count = len(self._search_results)
        has_s_sel = self._selected_search_track() is not None
        self.s_play_btn.setEnabled(has_s_sel)
        self.s_next_btn.setEnabled(has_s_sel)
        self.s_enqueue_btn.setEnabled(has_s_sel)
        self.s_add_pl_btn.setEnabled(has_s_sel)
        self.s_enqueue_all_btn.setEnabled(s_count > 0)

        # Playlist view actions
        pt_count = len(self._selected_playlist_tracks)
        pt_row = self.pl_tracks_list.currentRow()
        self.pl_play_all_btn.setEnabled(has_pl_sel and pt_count > 0)
        self.pl_append_all_btn.setEnabled(has_pl_sel and pt_count > 0)
        self.pl_up_btn.setEnabled(has_pl_sel and pt_row > 0)
        self.pl_down_btn.setEnabled(has_pl_sel and 0 <= pt_row < pt_count - 1)
        self.pl_del_track_btn.setEnabled(has_pl_sel and 0 <= pt_row < pt_count)

    def adjust_volume(self, delta: int) -> None:
        new_vol = max(0, min(100, self.volume_slider.value() + delta))
        self.volume_slider.setValue(new_vol)

    def _save_window_layout(self) -> None:
        try:
            geom_b64 = base64.b64encode(bytes(self.saveGeometry())).decode("ascii")
            self.storage.set_state("window_geometry", geom_b64)
            self.storage.set_state("splitter_sizes", self.main_splitter.sizes())
        except Exception:
            pass

    def _restore_window_layout(self) -> None:
        geom_b64 = self.storage.get_state("window_geometry")
        if isinstance(geom_b64, str) and geom_b64:
            try:
                raw = base64.b64decode(geom_b64.encode("ascii"))
                self.restoreGeometry(QByteArray(raw))
            except Exception:
                pass
        sizes = self.storage.get_state("splitter_sizes")
        if isinstance(sizes, list) and len(sizes) == 2 and all(isinstance(x, int) and x > 0 for x in sizes):
            self.main_splitter.setSizes(sizes)

    # ── System Tray & Lifecycle ────────────────────────────────────────────

    def _hide_to_tray(self) -> None:
        self.hide()
        self._trim_working_set()
        if not self._tray_notified:
            self._tray_notified = True
            self.tray_icon.showMessage(
                "Lite YTM",
                "Running in system tray with minimal memory and 0% GPU usage",
                self._app_icon,
                2200,
            )

    @staticmethod
    def _trim_working_set() -> None:
        """Releases unused Python/Qt pages back to Windows when hidden in tray during gaming."""
        try:
            gc.collect()
            k32 = ctypes.WinDLL("kernel32")
            k32.GetCurrentProcess.restype = ctypes.c_void_p
            k32.SetProcessWorkingSetSize.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t]
            k32.SetProcessWorkingSetSize(k32.GetCurrentProcess(), ctypes.c_size_t(-1), ctypes.c_size_t(-1))
        except Exception:
            pass

    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self.isVisible():
                self._hide_to_tray()
            else:
                self._restore_from_tray()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._force_quit and self.tray_icon.isVisible():
            event.ignore()
            self._hide_to_tray()
            return
        self._cleanup()
        event.accept()

    def _quit_completely(self) -> None:
        self._force_quit = True
        self._cleanup()
        self.close()

    def _start_warmup(self) -> None:
        if self._cleaned_up:
            return
        try:
            self._bg_executor.submit(self.yt.warmup)
        except RuntimeError:
            pass

    def _cleanup(self) -> None:
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self._save_window_layout()
        try:
            self.hotkeys.unregister_all()
        except Exception:
            pass
        try:
            self.queue.shutdown()
        except Exception:
            pass
        try:
            self._bg_executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        try:
            self.storage.close()
        except Exception:
            pass
        self.tray_icon.hide()

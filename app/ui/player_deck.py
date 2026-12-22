from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider, QVBoxLayout, QWidget

from app.models import RepeatMode, Track, format_duration
from app.ui.icons import icon as glyph_icon
from app.ui.queue_widget import ElidedLabel
from app.ui.styles import ThemeTokens
from app.ui.theme_surface import AudioMeterWidget, ImmersiveFrame, RulerSeekSlider


class PlayerDeckWidget(ImmersiveFrame):
    """
    Self-contained bottom media control deck (seek ruler, track metadata,
    centered transport controls, VU/ASCII meter, gaming audio toggles, volume & tray).
    Extracted from MainWindow to keep UI responsibilities modular and easy to maintain.
    """

    play_pause_clicked = Signal()
    prev_clicked = Signal()
    next_clicked = Signal()
    shuffle_clicked = Signal()
    repeat_clicked = Signal()
    seek_requested = Signal(float)
    volume_changed = Signal(int)
    mute_clicked = Signal()
    duck_clicked = Signal()
    voice_pocket_clicked = Signal()
    tray_clicked = Signal()
    favorite_clicked = Signal()

    def __init__(self, theme: ThemeTokens, parent=None) -> None:
        super().__init__(theme, role="deck", parent=parent)
        self.setObjectName("playerBar")
        self._is_seeking: bool = False
        self._duration_sec: float = 0.0
        self._current_status: str = "Idle"
        self._shuffle: bool = False
        self._repeat: RepeatMode = RepeatMode.OFF
        self._has_track: bool = False
        self._is_favorite: bool = False
        self._favorite_hotkey: str = ""

        self._build_ui()
        self._bind_internal_signals()
        self.refresh_icons()

    def _build_ui(self) -> None:
        pb_layout = QVBoxLayout(self)
        pb_layout.setContentsMargins(16, 10, 16, 10)
        pb_layout.setSpacing(7)

        # Row 1: Full-width Seek Bar with optional instrumentation ruler ticks
        seek_row = QHBoxLayout()
        seek_row.setSpacing(10)
        self.elapsed_label = QLabel("00:00")
        self.elapsed_label.setObjectName("monoTime")
        self.elapsed_label.setFixedWidth(44)

        self.seek_slider = RulerSeekSlider(self._theme, Qt.Orientation.Horizontal)
        self.seek_slider.setRange(0, 0)

        self.duration_label = QLabel("--:--")
        self.duration_label.setObjectName("monoTime")
        self.duration_label.setFixedWidth(44)
        self.duration_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        seek_row.addWidget(self.elapsed_label)
        seek_row.addWidget(self.seek_slider, stretch=1)
        seek_row.addWidget(self.duration_label)
        pb_layout.addLayout(seek_row)

        # Row 2: Balanced 3-Zone Deck (Left Info | Centered Transport | Right Audio & Tray)
        deck_row = QHBoxLayout()
        deck_row.setSpacing(12)

        # Left zone: 2-line track info (OLED well in Retro-Future) + Favorite heart toggle
        left_zone = QWidget()
        left_zone.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        left_zone.setMinimumWidth(180)
        lz_layout = QHBoxLayout(left_zone)
        lz_layout.setContentsMargins(0, 0, 0, 0)
        lz_layout.setSpacing(8)

        self._left_well = QFrame()
        self._left_well.setObjectName("oledWell")
        self._left_well.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._left_well.setMinimumWidth(120)
        self._li_layout = QVBoxLayout(self._left_well)
        self._li_layout.setSpacing(2)
        self._apply_well_margins()

        self.now_playing_label = ElidedLabel("Not playing")
        self.now_playing_label.setObjectName("trackTitle")
        self._li_layout.addWidget(self.now_playing_label)

        sub_row = QHBoxLayout()
        sub_row.setContentsMargins(0, 0, 0, 0)
        sub_row.setSpacing(8)
        self.now_playing_artist = ElidedLabel("Idle")
        self.now_playing_artist.setObjectName("mutedLabel")
        self.status_badge = QLabel("")
        self.status_badge.setObjectName("statusBadge")
        self.status_badge.setVisible(False)
        sub_row.addWidget(self.now_playing_artist, stretch=1)
        sub_row.addWidget(self.status_badge, stretch=0)
        self._li_layout.addLayout(sub_row)

        self.favorite_btn = QPushButton()
        self.favorite_btn.setObjectName("iconButton")
        self.favorite_btn.setIconSize(QSize(16, 16))
        self.favorite_btn.setToolTip("Add to Favorites")
        self.favorite_btn.setEnabled(False)

        lz_layout.addWidget(self._left_well, stretch=1)
        lz_layout.addWidget(self.favorite_btn, stretch=0)

        deck_row.addWidget(left_zone, stretch=1)

        # Center zone: Transport controls
        transport = QHBoxLayout()
        transport.setSpacing(6)

        self.shuffle_btn = QPushButton()
        self.shuffle_btn.setObjectName("iconButton")
        self.shuffle_btn.setToolTip("Shuffle: Off")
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

        # Right zone: Audio Meter + Voice Pocket + Quick Duck + Volume + Tray
        right_zone = QWidget()
        right_zone.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        rz_layout = QHBoxLayout(right_zone)
        rz_layout.setContentsMargins(0, 0, 0, 0)
        rz_layout.setSpacing(6)
        rz_layout.addStretch(1)

        self.audio_meter = AudioMeterWidget(self._theme, self)
        rz_layout.addWidget(self.audio_meter)

        self.voice_pocket_btn = QPushButton()
        self.voice_pocket_btn.setObjectName("iconButton")
        self.voice_pocket_btn.setToolTip("Voice Pocket EQ — dips 2.2 kHz for clearer in-game voice chat")
        self.voice_pocket_btn.setIconSize(QSize(16, 16))

        self.duck_btn = QPushButton()
        self.duck_btn.setObjectName("iconButton")
        self.duck_btn.setToolTip("Quick Duck — smoothly lowers volume during comms")
        self.duck_btn.setIconSize(QSize(16, 16))

        self.mute_btn = QPushButton()
        self.mute_btn.setObjectName("iconButton")
        self.mute_btn.setToolTip("Mute / Unmute")
        self.mute_btn.setIconSize(QSize(16, 16))

        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(75)
        self.volume_slider.setFixedWidth(78)

        self.volume_label = QLabel("75%")
        self.volume_label.setObjectName("monoTime")
        self.volume_label.setFixedWidth(36)
        self.volume_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.tray_btn = QPushButton()
        self.tray_btn.setObjectName("iconButton")
        self.tray_btn.setToolTip("Minimize to tray (0% GPU while gaming)")
        self.tray_btn.setIconSize(QSize(16, 16))

        rz_layout.addWidget(self.voice_pocket_btn)
        rz_layout.addWidget(self.duck_btn)
        rz_layout.addWidget(self.mute_btn)
        rz_layout.addWidget(self.volume_slider)
        rz_layout.addWidget(self.volume_label)
        rz_layout.addWidget(self.tray_btn)
        deck_row.addWidget(right_zone, stretch=1)

        pb_layout.addLayout(deck_row)

    def _bind_internal_signals(self) -> None:
        self.play_btn.clicked.connect(self.play_pause_clicked)
        self.prev_btn.clicked.connect(self.prev_clicked)
        self.next_btn.clicked.connect(self.next_clicked)
        self.shuffle_btn.clicked.connect(self.shuffle_clicked)
        self.repeat_btn.clicked.connect(self.repeat_clicked)

        self.seek_slider.sliderPressed.connect(self._on_seek_start)
        self.seek_slider.sliderMoved.connect(self._on_seek_drag)
        self.seek_slider.sliderReleased.connect(self._on_seek_end)
        self.seek_slider.clicked_value.connect(self._on_seek_click)

        self.volume_slider.valueChanged.connect(self.volume_changed)
        self.mute_btn.clicked.connect(self.mute_clicked)
        self.duck_btn.clicked.connect(self.duck_clicked)
        self.voice_pocket_btn.clicked.connect(self.voice_pocket_clicked)
        self.tray_btn.clicked.connect(self.tray_clicked)
        self.favorite_btn.clicked.connect(self.favorite_clicked)

    def _apply_well_margins(self) -> None:
        if self._theme.oled_well:
            self._li_layout.setContentsMargins(9, 4, 9, 4)
        else:
            self._li_layout.setContentsMargins(0, 0, 0, 0)

    # ── Theme & Icon Updates ───────────────────────────────────────────────

    def set_theme(self, theme: ThemeTokens) -> None:
        super().set_theme(theme)
        self._apply_well_margins()
        self.seek_slider.set_theme(theme)
        self.audio_meter.set_theme(theme)
        self.refresh_icons()

    def refresh_icons(self) -> None:
        t = self._theme
        soft = t.text_soft
        self.prev_btn.setIcon(glyph_icon("prev", soft, 16))
        self.next_btn.setIcon(glyph_icon("next", soft, 16))
        self.tray_btn.setIcon(glyph_icon("tray", soft, 16))
        self._update_play_icon()
        self.set_modes(self._shuffle, self._repeat)
        self.set_favorite_state(self._is_favorite)

    def set_favorite_state(
        self,
        is_favorite: bool,
        *,
        has_track: bool | None = None,
        hotkey: str | None = None,
    ) -> None:
        self._is_favorite = bool(is_favorite)
        if has_track is not None:
            self._has_track = bool(has_track)
        if hotkey is not None:
            self._favorite_hotkey = hotkey

        t = self._theme
        active = self._has_track and self._is_favorite
        self.favorite_btn.setEnabled(self._has_track)
        self.favorite_btn.setIcon(
            glyph_icon("heart_filled" if active else "heart", t.accent if active else t.text_muted, 16)
        )
        self.favorite_btn.setProperty("active", active)
        self.favorite_btn.style().unpolish(self.favorite_btn)
        self.favorite_btn.style().polish(self.favorite_btn)
        if not self._has_track:
            self.favorite_btn.setToolTip("Favorite track (no track loaded)")
        else:
            hk_part = f" ({self._favorite_hotkey})" if self._favorite_hotkey else ""
            action_txt = "Remove from Favorites" if active else "Add to Favorites"
            self.favorite_btn.setToolTip(f"{action_txt}{hk_part}")

    def _update_play_icon(self) -> None:
        name = "pause" if self._current_status == "Playing" else "play"
        self.play_btn.setIcon(glyph_icon(name, self._theme.accent_fg, 18))

    # ── State Updates from MainWindow / QueueManager ───────────────────────

    def set_track(self, track: Track | None) -> None:
        self._has_track = track is not None
        if track is None:
            self.now_playing_label.setText("Not playing")
            self.now_playing_label.setToolTip("")
            self.now_playing_artist.setText("Idle")
            self.elapsed_label.setText("00:00")
            self.duration_label.setText("--:--")
            self.seek_slider.setRange(0, 0)
            self._duration_sec = 0.0
            self.set_favorite_state(False, has_track=False)
            return

        self.now_playing_label.setText(track.title)
        self.now_playing_label.setToolTip(track.title)
        self.now_playing_artist.setText(track.artist)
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

    def set_status(self, status: str) -> None:
        self._current_status = status
        self._update_play_icon()
        is_playing = status == "Playing"
        self.audio_meter.set_playing(is_playing)
        if is_playing:
            self.set_badge("")
        else:
            self.set_badge("" if status == "Idle" else status)

    def set_badge(self, text: str, tooltip: str = "") -> None:
        clean = text.strip()
        if not clean or clean == "Playing":
            self.status_badge.setVisible(False)
            self.status_badge.setText("")
            self.status_badge.setToolTip("")
            return
        short = clean if len(clean) <= 32 else clean[:29] + "…"
        self.status_badge.setText(short)
        self.status_badge.setToolTip(tooltip or clean)
        self.status_badge.setVisible(True)

    def set_position(self, pos: float, *, animate_meter: bool = False) -> None:
        if animate_meter:
            self.audio_meter.tick()
        if self._is_seeking:
            return
        self.elapsed_label.setText(format_duration(pos))
        if self._duration_sec > 0:
            self.seek_slider.blockSignals(True)
            self.seek_slider.setValue(int(pos))
            self.seek_slider.blockSignals(False)

    def set_duration(self, duration: float) -> None:
        if duration > 0:
            self._duration_sec = duration
            self.seek_slider.setRange(0, int(duration))
            self.duration_label.setText(format_duration(duration))

    def set_modes(self, shuffle: bool, repeat: RepeatMode) -> None:
        self._shuffle = shuffle
        self._repeat = repeat
        t = self._theme

        self.shuffle_btn.setIcon(glyph_icon("shuffle", t.accent if shuffle else t.text_muted, 16))
        self.shuffle_btn.setProperty("active", shuffle)
        self.shuffle_btn.style().unpolish(self.shuffle_btn)
        self.shuffle_btn.style().polish(self.shuffle_btn)
        self.shuffle_btn.setToolTip("Shuffle: On" if shuffle else "Shuffle: Off")

        rep_icon = "repeat_one" if repeat == RepeatMode.ONE else "repeat"
        rep_active = repeat != RepeatMode.OFF
        self.repeat_btn.setIcon(glyph_icon(rep_icon, t.accent if rep_active else t.text_muted, 16))
        self.repeat_btn.setProperty("active", rep_active)
        self.repeat_btn.style().unpolish(self.repeat_btn)
        self.repeat_btn.style().polish(self.repeat_btn)
        rep_tips = {
            RepeatMode.OFF: "Repeat: Off",
            RepeatMode.ALL: "Repeat: All",
            RepeatMode.ONE: "Repeat: One track",
        }
        self.repeat_btn.setToolTip(rep_tips[repeat])

    def sync_audio_controls(
        self,
        *,
        muted: bool,
        duck_active: bool,
        duck_percent: int,
        effective_volume: int,
        voice_pocket: bool,
        voice_pocket_db: int,
        hotkeys: dict[str, str],
    ) -> None:
        t = self._theme

        is_zero = muted or self.volume_slider.value() == 0
        self.mute_btn.setIcon(glyph_icon("mute" if is_zero else "volume", t.accent if muted else t.text_soft, 16))
        self.mute_btn.setProperty("active", muted)
        self.mute_btn.style().unpolish(self.mute_btn)
        self.mute_btn.style().polish(self.mute_btn)
        mute_hk = f" ({hotkeys['mute']})" if hotkeys.get("mute") else ""
        self.mute_btn.setToolTip(f"{'Unmute' if muted else 'Mute'}{mute_hk}")

        self.duck_btn.setIcon(glyph_icon("duck", t.accent if duck_active else t.text_muted, 16))
        self.duck_btn.setProperty("active", duck_active)
        self.duck_btn.style().unpolish(self.duck_btn)
        self.duck_btn.style().polish(self.duck_btn)
        duck_hk = f" ({hotkeys['duck']})" if hotkeys.get("duck") else ""
        self.duck_btn.setToolTip(
            f"Quick Duck: {'ON' if duck_active else 'Off'} ({duck_percent}% vol){duck_hk}"
        )

        self.voice_pocket_btn.setIcon(glyph_icon("voice", t.accent if voice_pocket else t.text_muted, 16))
        self.voice_pocket_btn.setProperty("active", voice_pocket)
        self.voice_pocket_btn.style().unpolish(self.voice_pocket_btn)
        self.voice_pocket_btn.style().polish(self.voice_pocket_btn)
        vp_hk = f" ({hotkeys['voice_pocket']})" if hotkeys.get("voice_pocket") else ""
        self.voice_pocket_btn.setToolTip(
            f"Voice Pocket EQ: {'ON (-' + str(voice_pocket_db) + ' dB @ 2.2 kHz)' if voice_pocket else 'Off'}{vp_hk}"
        )

        if duck_active:
            self.volume_label.setText(f"{effective_volume}%↓")
        else:
            self.volume_label.setText(f"{self.volume_slider.value()}%")

    # ── Seek Slider Handlers ───────────────────────────────────────────────

    def _on_seek_start(self) -> None:
        self._is_seeking = True

    def _on_seek_drag(self, value: int) -> None:
        self.elapsed_label.setText(format_duration(value))

    def _on_seek_end(self) -> None:
        self._is_seeking = False
        self.seek_requested.emit(float(self.seek_slider.value()))

    def _on_seek_click(self, value: int) -> None:
        self.elapsed_label.setText(format_duration(value))
        self.seek_requested.emit(float(value))

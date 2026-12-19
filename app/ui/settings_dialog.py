from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QKeyEvent, QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
)

from app.hotkeys import DEFAULT_HOTKEYS, HOTKEY_ACTIONS, format_qt_key_event
from app.ui.icons import icon as glyph_icon
from app.ui.styles import ThemeTokens
from app.ui.theme_surface import apply_windows_titlebar_theme


class HotkeyCaptureButton(QPushButton):
    """Click to record a global hotkey combo (e.g. Ctrl+Shift+D or F8); Esc cancels."""

    binding_changed = Signal(str)

    def __init__(self, binding: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("hotkeyButton")
        self._binding = binding
        self._capturing = False
        self._conflict = False
        self._refresh_label()
        self.clicked.connect(self._start_capture)

    @property
    def binding(self) -> str:
        return self._binding

    def set_binding(self, binding: str, conflict: bool = False) -> None:
        self._binding = binding
        self._conflict = conflict
        self._capturing = False
        self._refresh_label()

    def _start_capture(self) -> None:
        self._capturing = True
        self._conflict = False
        self._refresh_label()
        self.setFocus()

    def _finish_capture(self, new_binding: str | None) -> None:
        self._capturing = False
        if new_binding is not None:
            self._binding = new_binding
            self._conflict = False
            self.binding_changed.emit(new_binding)
        self._refresh_label()

    def _refresh_label(self) -> None:
        if self._capturing:
            self.setText("Press keys… (Esc)")
        elif self._binding:
            self.setText(self._binding)
        else:
            self.setText("Not set")
        self.setProperty("capturing", self._capturing)
        self.setProperty("conflict", self._conflict)
        self.style().unpolish(self)
        self.style().polish(self)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not self._capturing:
            super().keyPressEvent(event)
            return

        key = event.key()
        if key == Qt.Key.Key_Escape:
            self._finish_capture(None)
            event.accept()
            return
        if key in (
            Qt.Key.Key_Control,
            Qt.Key.Key_Shift,
            Qt.Key.Key_Alt,
            Qt.Key.Key_Meta,
            Qt.Key.Key_AltGr,
        ):
            event.accept()
            return

        combo = format_qt_key_event(event.modifiers(), key)
        if combo:
            self._finish_capture(combo)
        event.accept()

    def focusOutEvent(self, event) -> None:  # type: ignore[override]
        if self._capturing:
            self._finish_capture(None)
        super().focusOutEvent(event)


class SettingsDialog(QDialog):
    """Compact dialog for Gaming Audio filters and custom Win32 global hotkeys."""

    def __init__(
        self,
        theme: ThemeTokens,
        *,
        voice_pocket: bool,
        voice_pocket_db: int,
        loudnorm: bool,
        duck_percent: int,
        hotkeys: dict[str, str],
        hotkey_status: dict[str, bool],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setModal(True)
        self.setFixedWidth(500)

        self._theme = theme
        self._capture_buttons: dict[str, HotkeyCaptureButton] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # ── Section 1: Gaming Audio ────────────────────────────────────────
        audio_title = QLabel("Gaming Audio")
        audio_title.setObjectName("sectionTitle")
        root.addWidget(audio_title)

        audio_card = QFrame()
        audio_card.setObjectName("settingsCard")
        ac_layout = QVBoxLayout(audio_card)
        ac_layout.setContentsMargins(12, 10, 12, 10)
        ac_layout.setSpacing(8)

        # Voice Pocket EQ row
        vp_row = QHBoxLayout()
        vp_row.setSpacing(8)
        self.vp_checkbox = QCheckBox("Voice Pocket EQ")
        self.vp_checkbox.setChecked(voice_pocket)
        self.vp_depth_combo = QComboBox()
        self.vp_depth_combo.addItem("Gentle (-3 dB)", 3)
        self.vp_depth_combo.addItem("Balanced (-5 dB)", 5)
        self.vp_depth_combo.addItem("Strong (-7 dB)", 7)
        self.vp_depth_combo.setFixedWidth(148)
        idx = self.vp_depth_combo.findData(voice_pocket_db)
        self.vp_depth_combo.setCurrentIndex(idx if idx >= 0 else 1)
        vp_row.addWidget(self.vp_checkbox, stretch=1)
        vp_row.addWidget(self.vp_depth_combo)
        ac_layout.addLayout(vp_row)

        vp_desc = QLabel("Dips 2.2 kHz mid-frequencies so in-game voice chat cuts through music (~0.1% CPU)")
        vp_desc.setObjectName("mutedLabel")
        vp_desc.setWordWrap(True)
        ac_layout.addWidget(vp_desc)

        # Loudness normalization row
        self.loudnorm_checkbox = QCheckBox("Loudness normalization")
        self.loudnorm_checkbox.setChecked(loudnorm)
        ac_layout.addWidget(self.loudnorm_checkbox)

        ln_desc = QLabel("Levels volume differences between quiet and loud YouTube uploads")
        ln_desc.setObjectName("mutedLabel")
        ln_desc.setWordWrap(True)
        ac_layout.addWidget(ln_desc)

        # Quick Duck level slider
        duck_row = QHBoxLayout()
        duck_row.setSpacing(10)
        duck_lbl = QLabel("Quick Duck volume")
        self.duck_slider = QSlider(Qt.Orientation.Horizontal)
        self.duck_slider.setRange(5, 50)
        self.duck_slider.setSingleStep(5)
        self.duck_slider.setValue(max(5, min(50, duck_percent)))
        self.duck_val_lbl = QLabel(f"{self.duck_slider.value()}%")
        self.duck_val_lbl.setObjectName("monoTime")
        self.duck_val_lbl.setFixedWidth(36)
        self.duck_val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.duck_slider.valueChanged.connect(lambda v: self.duck_val_lbl.setText(f"{v}%"))
        duck_row.addWidget(duck_lbl)
        duck_row.addWidget(self.duck_slider, stretch=1)
        duck_row.addWidget(self.duck_val_lbl)
        ac_layout.addLayout(duck_row)

        duck_desc = QLabel("Relative to your current volume (e.g. 25% fades 80% → 20% smoothly)")
        duck_desc.setObjectName("mutedLabel")
        ac_layout.addWidget(duck_desc)

        root.addWidget(audio_card)

        # ── Section 2: Global Hotkeys ──────────────────────────────────────
        hk_title = QLabel("Global Hotkeys (No Alt-Tab)")
        hk_title.setObjectName("sectionTitle")
        root.addWidget(hk_title)

        hk_card = QFrame()
        hk_card.setObjectName("settingsCard")
        hk_outer = QVBoxLayout(hk_card)
        hk_outer.setContentsMargins(12, 10, 12, 10)
        hk_outer.setSpacing(6)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(0, 1)

        clear_icon = glyph_icon("clear", theme.text_muted, 13)
        for row_idx, (action, label_text) in enumerate(HOTKEY_ACTIONS):
            lbl = QLabel(label_text)
            combo_str = hotkeys.get(action, "")
            has_conflict = bool(combo_str) and (hotkey_status.get(action) is False)

            btn = HotkeyCaptureButton(combo_str, self)
            btn.set_binding(combo_str, conflict=has_conflict)
            if has_conflict:
                btn.setToolTip("This shortcut is currently used by another app")
            btn.binding_changed.connect(lambda val, act=action: self._on_binding_captured(act, val))
            self._capture_buttons[action] = btn

            clr_btn = QPushButton()
            clr_btn.setObjectName("iconButton")
            clr_btn.setIcon(clear_icon)
            clr_btn.setIconSize(QSize(13, 13))
            clr_btn.setToolTip("Clear shortcut")
            clr_btn.clicked.connect(lambda _=False, act=action: self._clear_binding(act))

            grid.addWidget(lbl, row_idx, 0)
            grid.addWidget(btn, row_idx, 1)
            grid.addWidget(clr_btn, row_idx, 2)

        hk_outer.addLayout(grid)

        hk_note = QLabel(
            "Click any binding and press a combo (e.g. Ctrl+Shift+D or F8). "
            "Hardware media keys always work automatically."
        )
        hk_note.setObjectName("mutedLabel")
        hk_note.setWordWrap(True)
        hk_outer.addWidget(hk_note)

        root.addWidget(hk_card)

        # ── Footer Buttons ─────────────────────────────────────────────────
        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.reset_btn = QPushButton("Reset defaults")
        self.reset_btn.setObjectName("ghostButton")
        self.reset_btn.clicked.connect(self._reset_defaults)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("ghostButton")
        self.cancel_btn.clicked.connect(self.reject)

        self.save_btn = QPushButton("Save")
        self.save_btn.setObjectName("accentButton")
        self.save_btn.clicked.connect(self.accept)

        foot.addWidget(self.reset_btn)
        foot.addStretch(1)
        foot.addWidget(self.cancel_btn)
        foot.addWidget(self.save_btn)
        root.addLayout(foot)

    def _on_binding_captured(self, action: str, new_combo: str) -> None:
        # Clear duplicate binding on any other action automatically
        for other_action, btn in self._capture_buttons.items():
            if other_action != action and btn.binding.lower() == new_combo.lower():
                btn.set_binding("")

    def _clear_binding(self, action: str) -> None:
        btn = self._capture_buttons.get(action)
        if btn:
            btn.set_binding("")

    def _reset_defaults(self) -> None:
        self.vp_checkbox.setChecked(False)
        self.vp_depth_combo.setCurrentIndex(1)  # -5 dB
        self.loudnorm_checkbox.setChecked(False)
        self.duck_slider.setValue(25)
        for action, btn in self._capture_buttons.items():
            btn.set_binding(DEFAULT_HOTKEYS.get(action, ""))

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        apply_windows_titlebar_theme(int(self.winId()), self._theme)

    def get_values(self) -> dict[str, object]:
        return {
            "voice_pocket": self.vp_checkbox.isChecked(),
            "voice_pocket_db": int(self.vp_depth_combo.currentData() or 5),
            "loudnorm": self.loudnorm_checkbox.isChecked(),
            "duck_percent": int(self.duck_slider.value()),
            "hotkeys": {action: btn.binding for action, btn in self._capture_buttons.items()},
        }

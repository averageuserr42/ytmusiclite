from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app.hotkeys import DEFAULT_HOTKEYS, format_qt_key_event, normalize_hotkey, parse_hotkey
from app.models import Track
from app.mpv_engine import build_audio_filters
from app.single_instance import SingleInstanceGuard
from app.ui.main_window import MainWindow
from app.ui.settings_dialog import SettingsDialog
from app.updater import find_external_ytdlp, parse_sha256sums


_APP = QApplication.instance() or QApplication([])


def _pump(seconds: float = 0.15) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        _APP.processEvents()
        time.sleep(0.01)


class TestRuntimeAndUI(unittest.TestCase):
    def test_single_instance_guard_notifies_primary(self) -> None:
        name = f"lite_ytm_test_guard_{time.time_ns()}"
        primary = SingleInstanceGuard(server_name=name)
        secondary = SingleInstanceGuard(server_name=name)
        activated = [False]
        primary.activate_requested.connect(lambda: activated.__setitem__(0, True))
        try:
            self.assertTrue(primary.try_acquire())
            self.assertFalse(secondary.try_acquire())
            _pump(0.2)
            self.assertTrue(activated[0])
        finally:
            secondary.release()
            primary.release()

    def test_window_disabled_states_and_layout_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            data_dir = Path(td)
            win = MainWindow(data_dir=data_dir, enable_hotkeys=False)
            try:
                # Initially empty -> secondary actions disabled
                self.assertFalse(win.rename_pl_btn.isEnabled())
                self.assertFalse(win.delete_pl_btn.isEnabled())
                self.assertFalse(win.q_clear_btn.isEnabled())
                self.assertFalse(win.q_save_pl_btn.isEnabled())
                self.assertFalse(win.s_play_btn.isEnabled())
                self.assertFalse(win.pl_play_all_btn.isEnabled())

                # Add a playlist and track -> actions enable properly
                pl = win.storage.create_playlist("Focus")
                win.storage.add_tracks_to_playlist(pl.id, [Track("abc12345678", "Test Track", "Art", 180)])
                win._refresh_playlists(select_id=pl.id)
                self.assertTrue(win.rename_pl_btn.isEnabled())
                self.assertTrue(win.delete_pl_btn.isEnabled())
                self.assertTrue(win.pl_play_all_btn.isEnabled())

                # Volume adjust via global hotkey helper
                win.volume_slider.setValue(50)
                win.adjust_volume(10)
                self.assertEqual(win.volume_slider.value(), 60)
                win.adjust_volume(-25)
                self.assertEqual(win.volume_slider.value(), 35)

                # Resize and close cleanly -> layout persisted
                win.resize(910, 610)
                win._apply_theme("cyberpunk_pulse", save=True)
            finally:
                win._quit_completely()
                _pump(0.1)

            # Reopen and verify theme + layout persisted
            win2 = MainWindow(data_dir=data_dir, enable_hotkeys=False)
            try:
                self.assertEqual(win2._theme.key, "cyberpunk_pulse")
                self.assertIsNotNone(win2.storage.get_state("window_geometry"))
                self.assertIsNotNone(win2.storage.get_state("splitter_sizes"))
            finally:
                win2._quit_completely()
                _pump(0.1)

    def test_updater_sha256_parsing_and_binary_discovery(self) -> None:
        sample = (
            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa  yt-dlp\n"
            "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef  yt-dlp.exe\n"
        )
        self.assertEqual(
            parse_sha256sums(sample, "yt-dlp.exe"),
            "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
        )
        self.assertIsNone(parse_sha256sums(sample, "nonexistent.exe"))

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            self.assertIsNone(find_external_ytdlp(d))
            fake_exe = d / "bin" / "yt-dlp.exe"
            fake_exe.parent.mkdir(parents=True, exist_ok=True)
            fake_exe.write_bytes(b"MZ")
            self.assertEqual(find_external_ytdlp(d), fake_exe)

    def test_hotkey_parsing_and_audio_filters(self) -> None:
        self.assertEqual(normalize_hotkey("ctrl + shift + d"), "Ctrl+Shift+D")
        self.assertEqual(normalize_hotkey("f8"), "F8")
        self.assertEqual(normalize_hotkey("invalid+key+combo"), "")
        self.assertIsNotNone(parse_hotkey("Ctrl+Alt+M"))
        self.assertIsNotNone(parse_hotkey("F9"))
        self.assertIsNone(parse_hotkey(""))

        # Bare letter rejected; F-key allowed; modified letter allowed
        self.assertIsNone(format_qt_key_event(Qt.KeyboardModifier.NoModifier, int(Qt.Key.Key_M)))
        self.assertEqual(format_qt_key_event(Qt.KeyboardModifier.NoModifier, int(Qt.Key.Key_F8)), "F8")
        self.assertEqual(
            format_qt_key_event(
                Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
                int(Qt.Key.Key_D),
            ),
            "Ctrl+Shift+D",
        )

        # Audio filter builder
        self.assertEqual(build_audio_filters(False, 5, False), [])
        f_both = build_audio_filters(True, 5, True)
        self.assertEqual(len(f_both), 2)
        self.assertIn("equalizer=f=2200", f_both[0])
        self.assertIn("dynaudnorm", f_both[1])

    def test_settings_dialog_deduplicates_hotkeys(self) -> None:
        from app.ui.styles import get_theme

        dlg = SettingsDialog(
            get_theme("ascii_night"),
            voice_pocket=True,
            voice_pocket_db=5,
            loudnorm=True,
            duck_percent=20,
            hotkeys=dict(DEFAULT_HOTKEYS),
            hotkey_status={k: True for k in DEFAULT_HOTKEYS},
        )
        # Assign Ctrl+Alt+M (currently on 'mute') to 'duck' -> 'mute' should clear automatically
        dlg._capture_buttons["duck"].set_binding("Ctrl+Alt+M")
        dlg._on_binding_captured("duck", "Ctrl+Alt+M")
        vals = dlg.get_values()
        self.assertEqual(vals["hotkeys"]["duck"], "Ctrl+Alt+M")
        self.assertEqual(vals["hotkeys"]["mute"], "")
        self.assertTrue(vals["voice_pocket"])
        self.assertEqual(vals["duck_percent"], 20)
        dlg.close()

    def test_all_themes_and_player_deck_lifecycle(self) -> None:
        from app.ui.styles import THEMES, get_theme

        # Legacy theme keys gracefully migrate to Cyberpunk Pulse
        self.assertEqual(get_theme("flowcore_cyber").key, "cyberpunk_pulse")
        self.assertEqual(get_theme("flowcore_neon").key, "cyberpunk_pulse")

        with tempfile.TemporaryDirectory() as td:
            win = MainWindow(data_dir=Path(td), enable_hotkeys=False)
            try:
                # Streamlined tray menu: no Settings or Update entries, and every action has an icon
                tray_texts = [a.text() for a in win.tray_menu.actions() if not a.isSeparator()]
                self.assertFalse(any("Settings" in t or "Update" in t for t in tray_texts))
                for act in win.tray_menu.actions():
                    if not act.isSeparator():
                        self.assertFalse(act.icon().isNull(), f"Missing icon on tray action: {act.text()}")

                for key, tokens in THEMES.items():
                    win._apply_theme(key, save=False)
                    self.assertEqual(win._theme.key, key)
                    self.assertEqual(win.queue_empty_art.isHidden(), tokens.bg_pattern == "flat")

                # Exercise modular PlayerDeckWidget updates
                track = Track("dQw4w9WgXcQ", "Tenebre Rosso Sangue", "KEYGEN CHURCH", 268)
                win.deck.set_track(track)
                win.deck.set_status("Playing")
                win.deck.set_position(42.0, animate_meter=True)
                self.assertEqual(win.deck.elapsed_label.text(), "00:42")
                self.assertEqual(win.deck.duration_label.text(), "04:28")
                self.assertTrue(win.deck.audio_meter._playing)

                win.deck.set_status("Paused")
                self.assertFalse(win.deck.audio_meter._playing)
                self.assertEqual(win.deck.status_badge.text(), "Paused")
            finally:
                win._quit_completely()
                _pump(0.1)

    def test_quit_completely_releases_guard_and_blocks_resurrection(self) -> None:
        name = f"lite_ytm_test_quit_{time.time_ns()}"
        guard1 = SingleInstanceGuard(server_name=name)
        guard2 = SingleInstanceGuard(server_name=name)
        self.assertTrue(guard1.try_acquire())
        exited = [False]
        with tempfile.TemporaryDirectory() as td:
            win = MainWindow(data_dir=Path(td), enable_hotkeys=False)
            win.exited.connect(guard1.release)
            win.exited.connect(lambda: exited.__setitem__(0, True))
            win._quit_completely()
            _pump(0.1)

            self.assertTrue(exited[0])
            # Cleaned-up window must refuse resurrection
            win._restore_from_tray()
            self.assertFalse(win.isVisible())
            # New instance must immediately acquire lock without hitting a zombie socket
            try:
                self.assertTrue(guard2.try_acquire())
            finally:
                guard2.release()
                guard1.release()

    def test_favorites_ui_and_eco_qos_toggle(self) -> None:
        import sys

        from app.runtime import set_process_eco_mode

        if sys.platform == "win32":
            self.assertTrue(set_process_eco_mode(True))
            self.assertTrue(set_process_eco_mode(False))

        with tempfile.TemporaryDirectory() as td:
            win = MainWindow(data_dir=Path(td), enable_hotkeys=False)
            try:
                # Favorites exists and is pinned first; selecting it keeps Rename/Delete disabled
                fav = win._playlists[0]
                self.assertTrue(fav.is_system)
                self.assertEqual(fav.name, "Favorites")
                win._load_playlist_view(fav.id)
                self.assertFalse(win.rename_pl_btn.isEnabled())
                self.assertFalse(win.delete_pl_btn.isEnabled())

                # No track loaded -> heart disabled
                self.assertFalse(win.favorite_btn.isEnabled())

                # Load a track in queue -> heart enables and toggles cleanly
                track = Track("fav99999999", "Tenebre Rosso Sangue", "KEYGEN CHURCH", 268)
                win.queue._items = [track]
                win.queue._current_index = 0
                win._on_current_track_changed(track, 0)
                self.assertTrue(win.favorite_btn.isEnabled())
                self.assertFalse(bool(win.favorite_btn.property("active")))

                win._toggle_current_favorite()
                self.assertTrue(bool(win.favorite_btn.property("active")))
                self.assertTrue(win._act_tray_fav.isChecked())
                self.assertIn("fav99999999", win.storage.get_favorite_video_ids())

                win._toggle_current_favorite()
                self.assertFalse(bool(win.favorite_btn.property("active")))
                self.assertFalse(win._act_tray_fav.isChecked())
                self.assertNotIn("fav99999999", win.storage.get_favorite_video_ids())
            finally:
                win._quit_completely()
                _pump(0.1)


if __name__ == "__main__":
    unittest.main()

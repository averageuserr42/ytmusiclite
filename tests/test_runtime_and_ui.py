from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication

from app.models import Track
from app.single_instance import SingleInstanceGuard
from app.ui.main_window import MainWindow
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
                win._apply_theme("flowcore_cyber", save=True)
            finally:
                win._quit_completely()
                _pump(0.1)

            # Reopen and verify theme + layout persisted
            win2 = MainWindow(data_dir=data_dir, enable_hotkeys=False)
            try:
                self.assertEqual(win2._theme.key, "flowcore_cyber")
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


if __name__ == "__main__":
    unittest.main()

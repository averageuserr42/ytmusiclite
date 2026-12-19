from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from app.models import RepeatMode, Track
from app.queue_manager import QueueManager
from app.storage import Storage
from app.yt_service import ResolvedStream


_APP = QApplication.instance() or QApplication([])


class FakeEngine(QObject):
    position_changed = Signal(float)
    duration_changed = Signal(float)
    pause_changed = Signal(bool)
    volume_changed = Signal(int)
    buffering_changed = Signal(bool)
    track_ended = Signal(str, str)
    error_occurred = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.is_running = False
        self.loaded_urls: list[str] = []
        self.volume = 75
        self.muted = False

    def start(self) -> None:
        self.is_running = True

    def stop_engine(self) -> None:
        self.is_running = False

    def stop_playback(self) -> None:
        pass

    def load_url(self, stream_url: str, http_headers=None) -> None:  # noqa: ARG002
        self.loaded_urls.append(stream_url)

    def set_volume(self, v: int) -> None:
        self.volume = v

    def set_mute(self, m: bool) -> None:
        self.muted = m

    def set_audio_filters(self, filters: list[str]) -> None:
        self.audio_filters = list(filters)

    def toggle_pause(self) -> None:
        pass

    def seek_absolute(self, s: float) -> None:
        pass


class FakeYTService:
    def __init__(self, failing_ids: set[str] | None = None) -> None:
        self.failing_ids = failing_ids or set()

    def get_cached_stream(self, track: Track) -> ResolvedStream | None:  # noqa: ARG002
        return None

    def invalidate_cache(self, track: Track) -> None:  # noqa: ARG002
        pass

    def resolve_stream(
        self, track: Track, force_refresh: bool = False, fallback_mode: bool = False  # noqa: ARG002
    ) -> ResolvedStream:
        if track.video_id in self.failing_ids:
            raise RuntimeError(f"ERROR: [youtube] {track.video_id}: Video unavailable. This video is not available")
        return ResolvedStream(
            url=f"https://mock.stream/{track.video_id}",
            http_headers={},
            resolved_at=time.monotonic(),
            duration=track.duration or 180,
            title=track.title,
            artist=track.artist,
        )


def _pump(seconds: float = 0.25) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        _APP.processEvents()
        time.sleep(0.01)


class TestQueueManager(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self._tmp.name) / "test.db")
        self.engine = FakeEngine()

    def tearDown(self) -> None:
        self.storage.close()
        self._tmp.cleanup()

    def test_move_and_remove_preserves_current_index(self) -> None:
        qm = QueueManager(self.engine, FakeYTService(), self.storage)
        try:
            tracks = [Track(f"v{i}", f"Track {i}", "Art", 120) for i in range(4)]
            qm.enqueue_many(tracks, replace=True, start_playing=False)
            qm._current_index = 1  # Track 1 is active

            # Move Track 1 from index 1 -> 3
            qm.move_item(1, 3)
            self.assertEqual(qm.current_index, 3)
            self.assertEqual(qm.current_track.video_id, "v1")

            # Move Track 0 from index 0 -> 3 (past current) -> current shifts left to 2
            qm.move_item(0, 3)
            self.assertEqual(qm.current_index, 2)
            self.assertEqual(qm.current_track.video_id, "v1")

            # Remove Track before current -> current shifts left to 1
            qm.remove_item(0)
            self.assertEqual(qm.current_index, 1)
            self.assertEqual(qm.current_track.video_id, "v1")
        finally:
            qm.shutdown()

    def test_auto_skip_unavailable_and_marks_playlist(self) -> None:
        yt = FakeYTService(failing_ids={"dead_1"})
        qm = QueueManager(self.engine, yt, self.storage)
        try:
            pl = self.storage.create_playlist("List")
            t1 = Track("dead_1", "Broken", "A", 100)
            t2 = Track("good_2", "Working", "B", 200)
            self.storage.add_tracks_to_playlist(pl.id, [t1, t2])

            qm.enqueue_many([t1, t2], replace=True, start_playing=True)
            _pump(0.35)

            self.assertEqual(qm.current_index, 1)
            self.assertEqual(qm.current_track.video_id, "good_2")
            self.assertIn("https://mock.stream/good_2", self.engine.loaded_urls)
            self.assertTrue(qm.items[0].unavailable)

            db_tracks = self.storage.get_playlist_tracks(pl.id)
            self.assertTrue(db_tracks[0].unavailable)
            self.assertEqual(db_tracks[0].unavailable_reason, "Video unavailable")
            self.assertFalse(db_tracks[1].unavailable)
        finally:
            qm.shutdown()

    def test_all_unavailable_stops_without_infinite_loop(self) -> None:
        yt = FakeYTService(failing_ids={"d1", "d2"})
        qm = QueueManager(self.engine, yt, self.storage)
        try:
            qm.enqueue_many([Track("d1", "D1"), Track("d2", "D2")], replace=True, start_playing=True)
            _pump(0.35)

            self.assertFalse(qm.is_playing)
            self.assertTrue(all(t.unavailable for t in qm.items))
        finally:
            qm.shutdown()

    def test_repeat_one_does_not_loop_on_unavailable(self) -> None:
        yt = FakeYTService(failing_ids={"d1"})
        qm = QueueManager(self.engine, yt, self.storage)
        try:
            qm._repeat_mode = RepeatMode.ONE
            qm.enqueue_many([Track("d1", "Dead"), Track("ok1", "Live")], replace=True, start_playing=True)
            _pump(0.35)
            self.assertEqual(qm.current_index, 1)
            self.assertEqual(qm.current_track.video_id, "ok1")
        finally:
            qm.shutdown()

    def test_remove_unavailable_items(self) -> None:
        qm = QueueManager(self.engine, FakeYTService(), self.storage)
        try:
            t1 = Track("a", "A", unavailable=True)
            t2 = Track("b", "B", unavailable=False)
            t3 = Track("c", "C", unavailable=True)
            qm.enqueue_many([t1, t2, t3], replace=True, start_playing=False)
            qm._current_index = 1
            removed = qm.remove_unavailable_items()
            self.assertEqual(removed, 2)
            self.assertEqual([t.video_id for t in qm.items], ["b"])
            self.assertEqual(qm.current_index, 0)
        finally:
            qm.shutdown()

    def test_duck_voice_pocket_and_loudnorm_persistence(self) -> None:
        qm = QueueManager(self.engine, FakeYTService(), self.storage)
        try:
            self.engine.start()
            qm.set_volume(80)
            qm.set_duck_percent(25)
            self.assertEqual(qm.effective_volume, 80)

            qm.set_duck(True)
            self.assertTrue(qm.duck_active)
            self.assertEqual(qm.effective_volume, 20)
            _pump(0.3)
            self.assertEqual(self.engine.volume, 20)

            # Volume never increases when ducked even at very low base volume
            qm.set_volume(8)
            self.assertEqual(qm.effective_volume, 2)

            qm.set_duck(False)
            _pump(0.3)
            self.assertEqual(self.engine.volume, 8)

            qm.set_voice_pocket(True, cut_db=7)
            qm.set_loudnorm(True)
            self.assertEqual(len(self.engine.audio_filters), 2)
            self.assertIn("g=-7", self.engine.audio_filters[0])
            self.assertIn("dynaudnorm", self.engine.audio_filters[1])
        finally:
            qm.shutdown()

        # Reload in fresh QueueManager -> filters & duck_percent restored
        qm2 = QueueManager(FakeEngine(), FakeYTService(), self.storage)
        try:
            qm2.restore_session()
            self.assertTrue(qm2.voice_pocket)
            self.assertEqual(qm2.voice_pocket_db, 7)
            self.assertTrue(qm2.loudnorm)
            self.assertEqual(qm2.duck_percent, 25)
            self.assertFalse(qm2.duck_active)  # Never starts stuck in ducked state
        finally:
            qm2.shutdown()


if __name__ == "__main__":
    unittest.main()

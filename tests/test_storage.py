from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.models import RepeatMode, Track
from app.storage import Storage


class TestStorage(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "player.db"
        self.storage = Storage(self.db_path)

    def tearDown(self) -> None:
        self.storage.close()
        self._tmp.cleanup()

    def test_playlist_crud_and_ordering(self) -> None:
        pl = self.storage.create_playlist("Gaming")
        t1 = Track("aaa11111111", "One", "Artist 1", 120)
        t2 = Track("bbb22222222", "Two", "Artist 2", 180)
        t3 = Track("ccc33333333", "Three", "Artist 3", 240)

        self.storage.add_tracks_to_playlist(pl.id, [t1, t2, t3])
        self.storage.move_track_in_playlist(pl.id, 0, 2)
        ids = [t.video_id for t in self.storage.get_playlist_tracks(pl.id)]
        self.assertEqual(ids, ["bbb22222222", "ccc33333333", "aaa11111111"])

        self.storage.remove_track_from_playlist(pl.id, 1)
        ids = [t.video_id for t in self.storage.get_playlist_tracks(pl.id)]
        self.assertEqual(ids, ["bbb22222222", "aaa11111111"])

        self.storage.rename_playlist(pl.id, "Night Gaming")
        listed = self.storage.list_playlists()
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0].name, "Night Gaming")
        self.assertEqual(listed[0].track_count, 2)

        self.storage.delete_playlist(pl.id)
        self.assertEqual(self.storage.list_playlists(), [])

    def test_unavailable_marking_and_cleanup(self) -> None:
        pl = self.storage.create_playlist("Mix")
        t1 = Track("dead1111111", "Dead Track", "X", 100)
        t2 = Track("live2222222", "Live Track", "Y", 200)
        self.storage.add_tracks_to_playlist(pl.id, [t1, t2])

        updated = self.storage.mark_video_availability("dead1111111", True, "Video unavailable")
        self.assertEqual(updated, 1)

        listed = self.storage.list_playlists()
        self.assertEqual(listed[0].unavailable_count, 1)

        tracks = self.storage.get_playlist_tracks(pl.id)
        self.assertTrue(tracks[0].unavailable)
        self.assertEqual(tracks[0].unavailable_reason, "Video unavailable")
        self.assertFalse(tracks[1].unavailable)

        removed = self.storage.remove_unavailable_from_playlist(pl.id)
        self.assertEqual(removed, 1)
        remaining = self.storage.get_playlist_tracks(pl.id)
        self.assertEqual([t.video_id for t in remaining], ["live2222222"])

    def test_legacy_schema_migration(self) -> None:
        self.storage.close()
        legacy_path = Path(self._tmp.name) / "legacy.db"
        conn = sqlite3.connect(str(legacy_path))
        conn.executescript(
            """
            CREATE TABLE playlists (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
            CREATE TABLE playlist_tracks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                playlist_id INTEGER NOT NULL,
                position INTEGER NOT NULL,
                video_id TEXT NOT NULL,
                title TEXT NOT NULL,
                artist TEXT NOT NULL DEFAULT '',
                duration INTEGER NOT NULL DEFAULT 0,
                url TEXT NOT NULL
            );
            CREATE TABLE app_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO playlists (name, created_at) VALUES ('Old List', '2026-01-01');
            INSERT INTO playlist_tracks (playlist_id, position, video_id, title, artist, duration, url)
            VALUES (1, 0, 'vid12345678', 'Legacy Song', 'Old Artist', 150, 'https://youtu.be/vid12345678');
            """
        )
        conn.commit()
        conn.close()

        self.storage = Storage(legacy_path)
        tracks = self.storage.get_playlist_tracks(1)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0].title, "Legacy Song")
        self.assertFalse(tracks[0].unavailable)

    def test_session_roundtrip(self) -> None:
        t1 = Track("id_a", "A", "Art", 90)
        t2 = Track("id_b", "B", "Art", 110, unavailable=True, unavailable_reason="Private video")
        self.storage.save_session([t1, t2], current_index=1, volume=62, shuffle=True, repeat_mode=RepeatMode.ONE)

        sess = self.storage.load_session()
        self.assertEqual(len(sess["queue"]), 2)
        self.assertEqual(sess["current_index"], 1)
        self.assertEqual(sess["volume"], 62)
        self.assertTrue(sess["shuffle"])
        self.assertEqual(sess["repeat_mode"], RepeatMode.ONE)
        self.assertTrue(sess["queue"][1].unavailable)

    def test_favorites_pinning_deduplication_and_protection(self) -> None:
        user_pl = self.storage.create_playlist("Deadlock")
        fav = self.storage.ensure_favorites_playlist()
        self.assertTrue(fav.is_system)

        # Favorites is always pinned first in list_playlists()
        listed = self.storage.list_playlists()
        self.assertEqual([p.id for p in listed], [fav.id, user_pl.id])

        # System playlist cannot be renamed or deleted
        with self.assertRaises(ValueError):
            self.storage.rename_playlist(fav.id, "Other")
        with self.assertRaises(ValueError):
            self.storage.delete_playlist(fav.id)

        # Toggle adds to top of Favorites, deduplicates, and removes cleanly
        t1 = Track("fav11111111", "Track One", "Art 1", 180)
        t2 = Track("fav22222222", "Track Two", "Art 2", 200)
        self.assertTrue(self.storage.toggle_favorite(t1))
        self.assertTrue(self.storage.toggle_favorite(t2))
        self.assertEqual([t.video_id for t in self.storage.get_playlist_tracks(fav.id)], ["fav22222222", "fav11111111"])
        self.assertEqual(self.storage.get_favorite_video_ids(), {"fav11111111", "fav22222222"})

        # Direct add_tracks_to_playlist also deduplicates Favorites
        self.storage.add_tracks_to_playlist(fav.id, [t1, t2])
        self.assertEqual(len(self.storage.get_playlist_tracks(fav.id)), 2)

        # Second toggle removes t1 cleanly
        self.assertFalse(self.storage.toggle_favorite(t1))
        self.assertFalse(self.storage.is_favorite("fav11111111"))
        self.assertTrue(self.storage.is_favorite("fav22222222"))


if __name__ == "__main__":
    unittest.main()

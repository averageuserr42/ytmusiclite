from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.models import Playlist, RepeatMode, Track


FAVORITES_PLAYLIST_NAME = "Favorites"


class Storage:
    """Lightweight SQLite persistence for playlists and player session state."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS playlists (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    is_system INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS playlist_tracks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    playlist_id INTEGER NOT NULL,
                    position INTEGER NOT NULL,
                    video_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    artist TEXT NOT NULL DEFAULT '',
                    duration INTEGER NOT NULL DEFAULT 0,
                    url TEXT NOT NULL,
                    unavailable INTEGER NOT NULL DEFAULT 0,
                    unavailable_reason TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (playlist_id) REFERENCES playlists(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_playlist_tracks_pid
                    ON playlist_tracks (playlist_id, position);

                CREATE TABLE IF NOT EXISTS app_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            # Safe migrations for existing databases
            pl_cols = {
                row["name"]
                for row in self._conn.execute("PRAGMA table_info(playlists)").fetchall()
            }
            if "is_system" not in pl_cols:
                self._conn.execute(
                    "ALTER TABLE playlists ADD COLUMN is_system INTEGER NOT NULL DEFAULT 0"
                )
            cols = {
                row["name"]
                for row in self._conn.execute("PRAGMA table_info(playlist_tracks)").fetchall()
            }
            if "unavailable" not in cols:
                self._conn.execute(
                    "ALTER TABLE playlist_tracks ADD COLUMN unavailable INTEGER NOT NULL DEFAULT 0"
                )
            if "unavailable_reason" not in cols:
                self._conn.execute(
                    "ALTER TABLE playlist_tracks ADD COLUMN unavailable_reason TEXT NOT NULL DEFAULT ''"
                )

    def close(self) -> None:
        self._conn.close()

    # ── Playlists ──────────────────────────────────────────────────────────

    def list_playlists(self) -> list[Playlist]:
        rows = self._conn.execute(
            """
            SELECT p.id, p.name, p.is_system, COUNT(pt.id) AS track_count,
                   COALESCE(SUM(CASE WHEN pt.unavailable = 1 THEN 1 ELSE 0 END), 0) AS unavailable_count
            FROM playlists p
            LEFT JOIN playlist_tracks pt ON pt.playlist_id = p.id
            GROUP BY p.id
            ORDER BY p.is_system DESC, p.id ASC
            """
        ).fetchall()
        return [
            Playlist(
                id=row["id"],
                name=row["name"],
                track_count=row["track_count"],
                unavailable_count=row["unavailable_count"],
                is_system=bool(row["is_system"]),
            )
            for row in rows
        ]

    def _is_system_playlist(self, playlist_id: int) -> bool:
        row = self._conn.execute(
            "SELECT is_system FROM playlists WHERE id = ?",
            (playlist_id,),
        ).fetchone()
        return bool(row and row["is_system"])

    def ensure_favorites_playlist(self) -> Playlist:
        """Returns the pinned system Favorites playlist, creating or adopting it once if needed."""
        row = self._conn.execute(
            "SELECT id, name FROM playlists WHERE is_system = 1 ORDER BY id ASC LIMIT 1"
        ).fetchone()
        if row is not None:
            pid = int(row["id"])
        else:
            existing = self._conn.execute(
                "SELECT id FROM playlists WHERE LOWER(name) = LOWER(?) LIMIT 1",
                (FAVORITES_PLAYLIST_NAME,),
            ).fetchone()
            if existing is not None:
                pid = int(existing["id"])
                with self._conn:
                    self._conn.execute("UPDATE playlists SET is_system = 1 WHERE id = ?", (pid,))
            else:
                now = datetime.now(timezone.utc).isoformat()
                with self._conn:
                    cur = self._conn.execute(
                        "INSERT INTO playlists (name, created_at, is_system) VALUES (?, ?, 1)",
                        (FAVORITES_PLAYLIST_NAME, now),
                    )
                    pid = int(cur.lastrowid)

        for pl in self.list_playlists():
            if pl.id == pid:
                return pl
        return Playlist(id=pid, name=FAVORITES_PLAYLIST_NAME, is_system=True)

    def get_favorites_playlist_id(self) -> int | None:
        row = self._conn.execute(
            "SELECT id FROM playlists WHERE is_system = 1 ORDER BY id ASC LIMIT 1"
        ).fetchone()
        return int(row["id"]) if row is not None else None

    def get_favorite_video_ids(self) -> set[str]:
        pid = self.get_favorites_playlist_id()
        if pid is None:
            return set()
        rows = self._conn.execute(
            "SELECT DISTINCT video_id FROM playlist_tracks WHERE playlist_id = ?",
            (pid,),
        ).fetchall()
        return {str(row["video_id"]) for row in rows if row["video_id"]}

    def is_favorite(self, video_id: str) -> bool:
        if not video_id:
            return False
        pid = self.get_favorites_playlist_id()
        if pid is None:
            return False
        row = self._conn.execute(
            "SELECT 1 FROM playlist_tracks WHERE playlist_id = ? AND video_id = ? LIMIT 1",
            (pid, video_id),
        ).fetchone()
        return row is not None

    def toggle_favorite(self, track: Track) -> bool:
        """
        Adds track to the top of Favorites (deduplicated by video_id) if not present,
        or removes it if already favorited. Returns True if now favorited, False if removed.
        """
        if not track.video_id:
            return False
        fav = self.ensure_favorites_playlist()
        existing = self._conn.execute(
            "SELECT 1 FROM playlist_tracks WHERE playlist_id = ? AND video_id = ? LIMIT 1",
            (fav.id, track.video_id),
        ).fetchone()

        if existing is not None:
            remaining = [t for t in self.get_playlist_tracks(fav.id) if t.video_id != track.video_id]
            self.replace_playlist_tracks(fav.id, remaining)
            return False

        with self._conn:
            self._conn.execute(
                "UPDATE playlist_tracks SET position = position + 1 WHERE playlist_id = ?",
                (fav.id,),
            )
            self._conn.execute(
                """
                INSERT INTO playlist_tracks (
                    playlist_id, position, video_id, title, artist, duration, url, unavailable, unavailable_reason
                )
                VALUES (?, 0, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fav.id,
                    track.video_id,
                    track.title,
                    track.artist,
                    track.duration,
                    track.url,
                    1 if track.unavailable else 0,
                    track.unavailable_reason,
                ),
            )
        return True

    def create_playlist(self, name: str) -> Playlist:
        clean = name.strip()
        if not clean:
            raise ValueError("Playlist name can't be empty")
        now = datetime.now(timezone.utc).isoformat()
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO playlists (name, created_at) VALUES (?, ?)",
                (clean, now),
            )
            pid = int(cur.lastrowid)
        return Playlist(id=pid, name=clean, track_count=0)

    def rename_playlist(self, playlist_id: int, new_name: str) -> None:
        if self._is_system_playlist(playlist_id):
            raise ValueError("System playlist cannot be renamed")
        clean = new_name.strip()
        if not clean:
            raise ValueError("Playlist name can't be empty")
        with self._conn:
            self._conn.execute(
                "UPDATE playlists SET name = ? WHERE id = ?",
                (clean, playlist_id),
            )

    def delete_playlist(self, playlist_id: int) -> None:
        if self._is_system_playlist(playlist_id):
            raise ValueError("System playlist cannot be deleted")
        with self._conn:
            self._conn.execute("DELETE FROM playlists WHERE id = ?", (playlist_id,))

    def get_playlist_tracks(self, playlist_id: int) -> list[Track]:
        rows = self._conn.execute(
            """
            SELECT video_id, title, artist, duration, url, unavailable, unavailable_reason
            FROM playlist_tracks
            WHERE playlist_id = ?
            ORDER BY position ASC, id ASC
            """,
            (playlist_id,),
        ).fetchall()
        return [
            Track(
                video_id=row["video_id"],
                title=row["title"],
                artist=row["artist"],
                duration=row["duration"],
                url=row["url"],
                unavailable=bool(row["unavailable"]),
                unavailable_reason=str(row["unavailable_reason"] or ""),
            )
            for row in rows
        ]

    def add_tracks_to_playlist(self, playlist_id: int, tracks: list[Track]) -> None:
        if not tracks:
            return
        if self._is_system_playlist(playlist_id):
            existing_ids = {
                str(row["video_id"])
                for row in self._conn.execute(
                    "SELECT video_id FROM playlist_tracks WHERE playlist_id = ?",
                    (playlist_id,),
                ).fetchall()
            }
            deduped: list[Track] = []
            for t in tracks:
                if t.video_id and t.video_id not in existing_ids:
                    existing_ids.add(t.video_id)
                    deduped.append(t)
            tracks = deduped
            if not tracks:
                return
        row = self._conn.execute(
            "SELECT COALESCE(MAX(position), -1) AS max_pos FROM playlist_tracks WHERE playlist_id = ?",
            (playlist_id,),
        ).fetchone()
        start_pos = int(row["max_pos"]) + 1
        with self._conn:
            self._conn.executemany(
                """
                INSERT INTO playlist_tracks (
                    playlist_id, position, video_id, title, artist, duration, url, unavailable, unavailable_reason
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        playlist_id,
                        start_pos + i,
                        t.video_id,
                        t.title,
                        t.artist,
                        t.duration,
                        t.url,
                        1 if t.unavailable else 0,
                        t.unavailable_reason,
                    )
                    for i, t in enumerate(tracks)
                ],
            )

    def replace_playlist_tracks(self, playlist_id: int, tracks: list[Track]) -> None:
        with self._conn:
            self._conn.execute(
                "DELETE FROM playlist_tracks WHERE playlist_id = ?",
                (playlist_id,),
            )
            self._conn.executemany(
                """
                INSERT INTO playlist_tracks (
                    playlist_id, position, video_id, title, artist, duration, url, unavailable, unavailable_reason
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        playlist_id,
                        i,
                        t.video_id,
                        t.title,
                        t.artist,
                        t.duration,
                        t.url,
                        1 if t.unavailable else 0,
                        t.unavailable_reason,
                    )
                    for i, t in enumerate(tracks)
                ],
            )

    def mark_video_availability(self, video_id: str, unavailable: bool, reason: str = "") -> int:
        if not video_id:
            return 0
        with self._conn:
            cur = self._conn.execute(
                """
                UPDATE playlist_tracks
                SET unavailable = ?, unavailable_reason = ?
                WHERE video_id = ?
                """,
                (1 if unavailable else 0, reason if unavailable else "", video_id),
            )
            return int(cur.rowcount or 0)

    def remove_unavailable_from_playlist(self, playlist_id: int) -> int:
        tracks = self.get_playlist_tracks(playlist_id)
        remaining = [t for t in tracks if not t.unavailable]
        removed = len(tracks) - len(remaining)
        if removed > 0:
            self.replace_playlist_tracks(playlist_id, remaining)
        return removed

    def remove_track_from_playlist(self, playlist_id: int, index: int) -> None:
        tracks = self.get_playlist_tracks(playlist_id)
        if 0 <= index < len(tracks):
            tracks.pop(index)
            self.replace_playlist_tracks(playlist_id, tracks)

    def move_track_in_playlist(self, playlist_id: int, from_idx: int, to_idx: int) -> None:
        tracks = self.get_playlist_tracks(playlist_id)
        if 0 <= from_idx < len(tracks) and 0 <= to_idx < len(tracks) and from_idx != to_idx:
            item = tracks.pop(from_idx)
            tracks.insert(to_idx, item)
            self.replace_playlist_tracks(playlist_id, tracks)

    # ── App State / Session ────────────────────────────────────────────────

    def set_state(self, key: str, value: Any) -> None:
        payload = json.dumps(value, ensure_ascii=False)
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO app_state (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, payload),
            )

    def get_state(self, key: str, default: Any = None) -> Any:
        row = self._conn.execute(
            "SELECT value FROM app_state WHERE key = ?",
            (key,),
        ).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return default

    def save_session(
        self,
        queue: list[Track],
        current_index: int,
        volume: int,
        shuffle: bool,
        repeat_mode: RepeatMode,
        voice_pocket: bool = False,
        voice_pocket_db: int = 5,
        loudnorm: bool = False,
        duck_percent: int = 25,
    ) -> None:
        self.set_state("queue", [t.to_dict() for t in queue])
        self.set_state("current_index", current_index)
        self.set_state("volume", volume)
        self.set_state("shuffle", shuffle)
        self.set_state("repeat_mode", repeat_mode.value)
        self.set_state("voice_pocket", bool(voice_pocket))
        self.set_state("voice_pocket_db", int(voice_pocket_db))
        self.set_state("loudnorm", bool(loudnorm))
        self.set_state("duck_percent", int(duck_percent))

    def load_session(self) -> dict[str, Any]:
        raw_queue = self.get_state("queue", [])
        queue = [Track.from_dict(item) for item in raw_queue if isinstance(item, dict)]
        repeat_raw = self.get_state("repeat_mode", RepeatMode.OFF.value)
        try:
            repeat_mode = RepeatMode(repeat_raw)
        except ValueError:
            repeat_mode = RepeatMode.OFF
        return {
            "queue": queue,
            "current_index": int(self.get_state("current_index", -1)),
            "volume": int(self.get_state("volume", 75)),
            "shuffle": bool(self.get_state("shuffle", False)),
            "repeat_mode": repeat_mode,
            "voice_pocket": bool(self.get_state("voice_pocket", False)),
            "voice_pocket_db": int(self.get_state("voice_pocket_db", 5)),
            "loudnorm": bool(self.get_state("loudnorm", False)),
            "duck_percent": int(self.get_state("duck_percent", 25)),
        }

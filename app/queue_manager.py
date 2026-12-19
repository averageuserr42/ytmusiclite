from __future__ import annotations

import random
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, QTimer, Signal

from app.models import RepeatMode, Track
from app.mpv_engine import MpvEngine, build_audio_filters
from app.storage import Storage
from app.yt_service import ResolvedStream, YouTubeService


def _short_error_reason(raw: str) -> str:
    low = (raw or "").lower()
    if "private video" in low:
        return "Private video"
    if "sign in to confirm your age" in low or "age-restricted" in low:
        return "Age-restricted"
    if "copyright" in low or "blocked it" in low:
        return "Blocked by copyright"
    if "account associated with this video has been terminated" in low or "removed" in low or "deleted" in low:
        return "Video removed"
    if "video unavailable" in low or "not available" in low or "unavailable" in low:
        return "Video unavailable"
    if "members-only" in low or "join this channel" in low:
        return "Members-only"
    if "403" in low:
        return "Access denied (403)"
    if "404" in low:
        return "Not found (404)"
    cleaned = raw.strip().splitlines()[-1] if raw and raw.strip() else "Playback error"
    return cleaned[:64] + ("…" if len(cleaned) > 64 else "")


class QueueManager(QObject):
    """Manages playback queue, track resolution, next-track prefetch, shuffle, and repeat."""

    queue_changed = Signal()
    playlists_updated = Signal()
    current_track_changed = Signal(object, int)  # Track | None, index
    state_changed = Signal(str)  # human-readable status: "Остановлено", "Загрузка...", "Играет", "Пауза"
    playback_error = Signal(str)  # non-blocking notification message
    modes_changed = Signal(bool, object)  # shuffle, RepeatMode
    audio_settings_changed = Signal()  # duck, voice_pocket, loudnorm, mute

    # Internal thread-safe bridge signals
    _stream_ready = Signal(int, int, object)  # request_id, index, ResolvedStream
    _stream_failed = Signal(int, int, str)  # request_id, index, error

    def __init__(
        self,
        engine: MpvEngine,
        yt_service: YouTubeService,
        storage: Storage,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.yt = yt_service
        self.storage = storage

        self._items: list[Track] = []
        self._current_index: int = -1
        self._shuffle: bool = False
        self._repeat_mode: RepeatMode = RepeatMode.OFF
        self._volume: int = 75
        self._effective_volume: float = 75.0
        self._muted: bool = False
        self._duck_active: bool = False
        self._duck_percent: int = 25  # Relative % of base volume when ducked
        self._duck_target: float = 75.0
        self._duck_step_delta: float = 0.0
        self._duck_steps_left: int = 0
        self._voice_pocket: bool = False
        self._voice_pocket_db: int = 5
        self._loudnorm: bool = False
        self._is_paused: bool = False
        self._is_playing: bool = False
        self._shutting_down: bool = False
        self._request_id: int = 0
        self._retried_current: bool = False
        self._consecutive_failures: int = 0

        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="stream-resolver")

        # Smooth 200ms volume ramp timer for Quick Duck
        self._duck_timer = QTimer(self)
        self._duck_timer.setInterval(20)
        self._duck_timer.timeout.connect(self._on_duck_tick)

        # Debounced session autosave so queue & volume survive unexpected shutdowns
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(1000)
        self._autosave_timer.timeout.connect(self.save_session)

        self._stream_ready.connect(self._on_stream_ready)
        self._stream_failed.connect(self._on_stream_failed)
        self.queue_changed.connect(self._schedule_autosave)
        self.current_track_changed.connect(lambda *_: self._schedule_autosave())
        self.modes_changed.connect(lambda *_: self._schedule_autosave())

        self.engine.track_ended.connect(self._on_mpv_track_ended)
        self.engine.pause_changed.connect(self._on_mpv_pause_changed)
        self.engine.buffering_changed.connect(self._on_mpv_buffering_changed)
        self.engine.position_changed.connect(self._on_mpv_position_changed)
        self.engine.error_occurred.connect(self.playback_error.emit)

    # ── Properties ─────────────────────────────────────────────────────────

    @property
    def items(self) -> list[Track]:
        return list(self._items)

    @property
    def current_index(self) -> int:
        return self._current_index

    @property
    def current_track(self) -> Track | None:
        if 0 <= self._current_index < len(self._items):
            return self._items[self._current_index]
        return None

    @property
    def shuffle(self) -> bool:
        return self._shuffle

    @property
    def repeat_mode(self) -> RepeatMode:
        return self._repeat_mode

    @property
    def volume(self) -> int:
        return self._volume

    @property
    def is_paused(self) -> bool:
        return self._is_paused

    @property
    def is_playing(self) -> bool:
        return self._is_playing

    @property
    def muted(self) -> bool:
        return self._muted

    @property
    def duck_active(self) -> bool:
        return self._duck_active

    @property
    def duck_percent(self) -> int:
        return self._duck_percent

    @property
    def voice_pocket(self) -> bool:
        return self._voice_pocket

    @property
    def voice_pocket_db(self) -> int:
        return self._voice_pocket_db

    @property
    def loudnorm(self) -> bool:
        return self._loudnorm

    @property
    def effective_volume(self) -> int:
        if not self._duck_active:
            return self._volume
        if self._volume <= 0:
            return 0
        return max(1, int(round(self._volume * self._duck_percent / 100.0)))

    # ── Session Persistence ────────────────────────────────────────────────

    def restore_session(self) -> None:
        state = self.storage.load_session()
        self._items = state["queue"]
        idx = state["current_index"]
        self._current_index = idx if 0 <= idx < len(self._items) else (-1 if not self._items else 0)
        self._volume = max(0, min(100, state["volume"]))
        self._effective_volume = float(self._volume)
        self._shuffle = state["shuffle"]
        self._repeat_mode = state["repeat_mode"]
        self._voice_pocket = bool(state.get("voice_pocket", False))
        self._voice_pocket_db = max(2, min(10, int(state.get("voice_pocket_db", 5))))
        self._loudnorm = bool(state.get("loudnorm", False))
        self._duck_percent = max(5, min(60, int(state.get("duck_percent", 25))))
        self._apply_audio_filters()

        self.queue_changed.emit()
        self.current_track_changed.emit(self.current_track, self._current_index)
        self.modes_changed.emit(self._shuffle, self._repeat_mode)
        self.audio_settings_changed.emit()

    def _schedule_autosave(self) -> None:
        if not self._shutting_down:
            self._autosave_timer.start()

    def save_session(self) -> None:
        self.storage.save_session(
            queue=self._items,
            current_index=self._current_index,
            volume=self._volume,
            shuffle=self._shuffle,
            repeat_mode=self._repeat_mode,
            voice_pocket=self._voice_pocket,
            voice_pocket_db=self._voice_pocket_db,
            loudnorm=self._loudnorm,
            duck_percent=self._duck_percent,
        )

    def shutdown(self) -> None:
        self._shutting_down = True
        self._autosave_timer.stop()
        self._duck_timer.stop()
        self._request_id += 1
        self._is_playing = False
        self.save_session()
        self._executor.shutdown(wait=False, cancel_futures=True)
        self.engine.stop_engine()

    # ── Queue Manipulation ─────────────────────────────────────────────────

    def enqueue(self, track: Track, auto_play_if_empty: bool = False) -> None:
        was_empty = len(self._items) == 0
        self._items.append(track)
        self.queue_changed.emit()
        if was_empty and auto_play_if_empty:
            self.play_index(0)
        else:
            self._prefetch_next()

    def enqueue_next(self, track: Track) -> None:
        if not self._items or self._current_index < 0:
            self._items.append(track)
            self.queue_changed.emit()
            return
        insert_pos = self._current_index + 1
        self._items.insert(insert_pos, track)
        self.queue_changed.emit()
        self._prefetch_next()

    def play_track_now(self, track: Track) -> None:
        if not self._items or self._current_index < 0:
            self._items.append(track)
            target_idx = len(self._items) - 1
        else:
            target_idx = self._current_index + 1
            self._items.insert(target_idx, track)
        self.queue_changed.emit()
        self.play_index(target_idx)

    def enqueue_many(self, tracks: list[Track], replace: bool = False, start_playing: bool = True) -> None:
        if not tracks:
            return
        if replace:
            self._items = list(tracks)
            first_avail = next((i for i, t in enumerate(self._items) if not t.unavailable), 0)
            self._current_index = first_avail
            self.queue_changed.emit()
            if start_playing:
                self.play_index(first_avail)
            else:
                self.current_track_changed.emit(self.current_track, self._current_index)
        else:
            start_idx = len(self._items)
            self._items.extend(tracks)
            self.queue_changed.emit()
            if start_playing and not self._is_playing:
                first_avail = next(
                    (i for i in range(start_idx, len(self._items)) if not self._items[i].unavailable),
                    start_idx,
                )
                self.play_index(first_avail)
            else:
                self._prefetch_next()

    def move_item(self, from_idx: int, to_idx: int) -> None:
        if from_idx == to_idx:
            return
        if not (0 <= from_idx < len(self._items) and 0 <= to_idx < len(self._items)):
            return

        item = self._items.pop(from_idx)
        self._items.insert(to_idx, item)

        # Keep current_index pointing to the same active track
        if self._current_index == from_idx:
            self._current_index = to_idx
        elif from_idx < self._current_index <= to_idx:
            self._current_index -= 1
        elif to_idx <= self._current_index < from_idx:
            self._current_index += 1

        self.queue_changed.emit()
        self.current_track_changed.emit(self.current_track, self._current_index)
        self._prefetch_next()

    def remove_item(self, idx: int) -> None:
        if not (0 <= idx < len(self._items)):
            return

        removing_current = idx == self._current_index
        self._items.pop(idx)

        if not self._items:
            self._current_index = -1
            self.stop()
            self.queue_changed.emit()
            self.current_track_changed.emit(None, -1)
            return

        if idx < self._current_index:
            self._current_index -= 1
            self.queue_changed.emit()
            self.current_track_changed.emit(self.current_track, self._current_index)
        elif removing_current:
            if self._current_index >= len(self._items):
                self._current_index = len(self._items) - 1
            self.queue_changed.emit()
            if self._is_playing:
                self.play_index(self._current_index)
            else:
                self.current_track_changed.emit(self.current_track, self._current_index)
        else:
            self.queue_changed.emit()

        self._prefetch_next()

    def clear_queue(self) -> None:
        self._items.clear()
        self._current_index = -1
        self._consecutive_failures = 0
        self.stop()
        self.queue_changed.emit()
        self.current_track_changed.emit(None, -1)

    def remove_unavailable_items(self) -> int:
        if not self._items:
            return 0
        cur_track = self.current_track
        new_items = [t for t in self._items if not t.unavailable]
        removed = len(self._items) - len(new_items)
        if removed == 0:
            return 0
        self._items = new_items
        if not self._items:
            self._current_index = -1
            self.stop()
        elif cur_track is not None and not cur_track.unavailable and cur_track in self._items:
            self._current_index = self._items.index(cur_track)
        else:
            self._current_index = min(max(0, self._current_index), len(self._items) - 1)
        self.queue_changed.emit()
        self.current_track_changed.emit(self.current_track, self._current_index)
        return removed

    # ── Playback Control ───────────────────────────────────────────────────

    def play_index(
        self,
        idx: int,
        force_refresh: bool = False,
        fallback_mode: bool = False,
        auto_skip: bool = False,
    ) -> None:
        if not (0 <= idx < len(self._items)):
            return

        if not auto_skip and not force_refresh:
            self._consecutive_failures = 0

        self._current_index = idx
        track = self._items[idx]
        self._request_id += 1
        req_id = self._request_id
        self._is_playing = True
        self._is_paused = False
        if not force_refresh:
            self._retried_current = False

        self.current_track_changed.emit(track, idx)
        self.queue_changed.emit()
        self.state_changed.emit("Loading…" if not fallback_mode else "Retrying…")

        # Resolve stream URL asynchronously so UI never blocks
        self._executor.submit(self._resolve_worker, req_id, idx, track, force_refresh, fallback_mode)

    def _resolve_worker(
        self, req_id: int, idx: int, track: Track, force_refresh: bool, fallback_mode: bool
    ) -> None:
        try:
            resolved = self.yt.resolve_stream(
                track, force_refresh=force_refresh, fallback_mode=fallback_mode
            )
            self._stream_ready.emit(req_id, idx, resolved)
        except Exception as exc:
            self._stream_failed.emit(req_id, idx, str(exc))

    def _on_stream_ready(self, req_id: int, idx: int, resolved: ResolvedStream) -> None:
        if self._shutting_down or req_id != self._request_id:
            return  # Stale request or app shutting down

        if 0 <= idx < len(self._items):
            if resolved.duration > 0 and self._items[idx].duration <= 0:
                self._items[idx].duration = resolved.duration
                self.queue_changed.emit()

        try:
            if not self.engine.is_running:
                self.engine.start()
                self.engine.set_volume(self.effective_volume)
                self.engine.set_mute(self._muted)
                self._apply_audio_filters()
            self.engine.load_url(resolved.url, resolved.http_headers)
            self._is_playing = True
            self._is_paused = False
            self.state_changed.emit("Playing")
            self._prefetch_next()
        except Exception as exc:
            self._is_playing = False
            self.state_changed.emit("Error")
            self.playback_error.emit(str(exc))

    def _on_stream_failed(self, req_id: int, idx: int, error: str) -> None:
        if self._shutting_down or req_id != self._request_id:
            return
        self._handle_track_failure(idx, error)

    def _handle_track_failure(self, idx: int, raw_error: str) -> None:
        reason = _short_error_reason(raw_error)
        title = "Track"
        if 0 <= idx < len(self._items):
            failed = self._items[idx]
            title = failed.title
            self._mark_track_availability(failed.video_id, unavailable=True, reason=reason)

        self._consecutive_failures += 1
        self.playback_error.emit(f"Skipped “{title}” · {reason}")

        # Auto-skip to next available track without blocking the user
        if self._items and self._consecutive_failures < len(self._items):
            nxt = self._compute_next_index(auto=True, skip_unavailable=True, ignore_repeat_one=True)
            if nxt is not None and nxt != idx:
                self.play_index(nxt, auto_skip=True)
                return

        self._is_playing = False
        self._is_paused = False
        self.state_changed.emit("No playable tracks")

    def _mark_track_availability(self, video_id: str, unavailable: bool, reason: str = "") -> None:
        changed_queue = False
        for item in self._items:
            if item.video_id == video_id:
                if item.unavailable != unavailable or item.unavailable_reason != reason:
                    item.unavailable = unavailable
                    item.unavailable_reason = reason if unavailable else ""
                    changed_queue = True

        updated_db = self.storage.mark_video_availability(video_id, unavailable, reason)
        if changed_queue:
            self.queue_changed.emit()
        if updated_db > 0:
            self.playlists_updated.emit()

    def toggle_play_pause(self) -> None:
        if not self._items:
            return
        if not self._is_playing:
            target = self._current_index if 0 <= self._current_index < len(self._items) else 0
            self.play_index(target)
        else:
            self.engine.toggle_pause()

    def stop(self) -> None:
        self._request_id += 1
        self._is_playing = False
        self._is_paused = False
        self.engine.stop_playback()
        self.state_changed.emit("Idle")

    def seek(self, seconds: float) -> None:
        if self._is_playing:
            self.engine.seek_absolute(seconds)

    def set_volume(self, volume: int) -> None:
        clamped = max(0, min(100, int(volume)))
        if clamped != self._volume:
            self._volume = clamped
            self._schedule_autosave()
        self._duck_timer.stop()
        target = self.effective_volume
        self._effective_volume = float(target)
        if self.engine.is_running:
            self.engine.set_volume(target)

    def set_mute(self, muted: bool) -> None:
        self._muted = bool(muted)
        if self.engine.is_running:
            self.engine.set_mute(self._muted)
        self.audio_settings_changed.emit()

    def toggle_mute(self) -> bool:
        self.set_mute(not self._muted)
        return self._muted

    def toggle_duck(self) -> bool:
        self.set_duck(not self._duck_active)
        return self._duck_active

    def set_duck(self, active: bool) -> None:
        active = bool(active)
        if active == self._duck_active:
            return
        self._duck_active = active
        target = float(self.effective_volume)
        self._start_volume_ramp(target, steps=10)
        self.audio_settings_changed.emit()

    def _start_volume_ramp(self, target: float, steps: int = 10) -> None:
        if not self.engine.is_running or steps <= 1:
            self._duck_timer.stop()
            self._effective_volume = target
            if self.engine.is_running:
                self.engine.set_volume(int(round(target)))
            return
        self._duck_target = target
        self._duck_steps_left = steps
        self._duck_step_delta = (target - self._effective_volume) / steps
        self._duck_timer.start()

    def _on_duck_tick(self) -> None:
        if self._duck_steps_left <= 1:
            self._duck_timer.stop()
            self._effective_volume = self._duck_target
            if self.engine.is_running:
                self.engine.set_volume(int(round(self._duck_target)))
            return
        self._duck_steps_left -= 1
        self._effective_volume += self._duck_step_delta
        if self.engine.is_running:
            self.engine.set_volume(int(round(self._effective_volume)))

    def set_duck_percent(self, percent: int) -> None:
        clamped = max(5, min(60, int(percent)))
        if clamped != self._duck_percent:
            self._duck_percent = clamped
            if self._duck_active:
                self._start_volume_ramp(float(self.effective_volume), steps=6)
            self._schedule_autosave()
            self.audio_settings_changed.emit()

    def toggle_voice_pocket(self) -> bool:
        self.set_voice_pocket(not self._voice_pocket)
        return self._voice_pocket

    def set_voice_pocket(self, enabled: bool, cut_db: int | None = None) -> None:
        self._voice_pocket = bool(enabled)
        if cut_db is not None:
            self._voice_pocket_db = max(2, min(10, int(cut_db)))
        self._apply_audio_filters()
        self._schedule_autosave()
        self.audio_settings_changed.emit()

    def toggle_loudnorm(self) -> bool:
        self.set_loudnorm(not self._loudnorm)
        return self._loudnorm

    def set_loudnorm(self, enabled: bool) -> None:
        self._loudnorm = bool(enabled)
        self._apply_audio_filters()
        self._schedule_autosave()
        self.audio_settings_changed.emit()

    def _apply_audio_filters(self) -> None:
        filters = build_audio_filters(
            voice_pocket=self._voice_pocket,
            voice_pocket_db=self._voice_pocket_db,
            loudnorm=self._loudnorm,
        )
        if hasattr(self.engine, "set_audio_filters"):
            self.engine.set_audio_filters(filters)

    def toggle_shuffle(self) -> None:
        self._shuffle = not self._shuffle
        self.modes_changed.emit(self._shuffle, self._repeat_mode)

    def cycle_repeat(self) -> None:
        self._repeat_mode = self._repeat_mode.next()
        self.modes_changed.emit(self._shuffle, self._repeat_mode)

    # ── Navigation & Prefetch ──────────────────────────────────────────────

    def _compute_next_index(
        self,
        auto: bool = False,
        skip_unavailable: bool = True,
        ignore_repeat_one: bool = False,
    ) -> int | None:
        n = len(self._items)
        if n == 0:
            return None

        if (
            auto
            and not ignore_repeat_one
            and self._repeat_mode == RepeatMode.ONE
            and 0 <= self._current_index < n
            and (not skip_unavailable or not self._items[self._current_index].unavailable)
        ):
            return self._current_index

        if self._shuffle:
            candidates = [
                i
                for i in range(n)
                if i != self._current_index and (not skip_unavailable or not self._items[i].unavailable)
            ]
            if candidates:
                return random.choice(candidates)
            if (
                0 <= self._current_index < n
                and not self._items[self._current_index].unavailable
                and (self._repeat_mode != RepeatMode.OFF or not auto)
            ):
                return self._current_index
            return None

        start = self._current_index + 1
        # First scan forward to end of queue
        for i in range(start, n):
            if not skip_unavailable or not self._items[i].unavailable:
                return i

        # Wrap around if RepeatMode.ALL
        if self._repeat_mode == RepeatMode.ALL:
            end = max(0, min(self._current_index + 1, n))
            for i in range(0, end):
                if not skip_unavailable or not self._items[i].unavailable:
                    return i

        return None

    def next_track(self, auto: bool = False) -> None:
        nxt = self._compute_next_index(auto=auto, skip_unavailable=True)
        if nxt is not None:
            self.play_index(nxt, auto_skip=auto)
        else:
            self._is_playing = False
            self.state_changed.emit("Queue finished")

    def prev_track(self) -> None:
        n = len(self._items)
        if n == 0:
            return
        # Scan backward skipping already-known unavailable tracks
        for i in range(self._current_index - 1, -1, -1):
            if not self._items[i].unavailable:
                self.play_index(i)
                return
        if self._repeat_mode == RepeatMode.ALL:
            for i in range(n - 1, max(self._current_index, 0) - 1, -1):
                if not self._items[i].unavailable:
                    self.play_index(i)
                    return
        self.play_index(max(0, self._current_index))

    def _prefetch_next(self) -> None:
        if self._shuffle:
            return
        nxt = self._compute_next_index(auto=True, skip_unavailable=True)
        if nxt is None or nxt == self._current_index:
            return
        track = self._items[nxt]
        if track.unavailable or self.yt.get_cached_stream(track) is not None:
            return
        self._executor.submit(self._prefetch_worker, track)

    def _prefetch_worker(self, track: Track) -> None:
        try:
            self.yt.resolve_stream(track)
        except Exception:
            pass  # Silent prefetch; real error handled if user actually plays it

    # ── Engine Event Handlers ──────────────────────────────────────────────

    def _on_mpv_position_changed(self, pos: float) -> None:
        if not self._is_playing or pos < 0.2:
            return
        self._consecutive_failures = 0
        track = self.current_track
        if track is not None and track.unavailable:
            # User retried an unavailable track and it actually played -> clear the flag
            self._mark_track_availability(track.video_id, unavailable=False, reason="")

    def _on_mpv_track_ended(self, reason: str, detail: str = "") -> None:
        if not self._is_playing or self._shutting_down:
            return
        if reason == "eof":
            self._consecutive_failures = 0
            self.next_track(auto=True)
        elif reason == "error":
            track = self.current_track
            if track:
                self.yt.invalidate_cache(track)
            if not self._retried_current and 0 <= self._current_index < len(self._items):
                # Automatic one-shot retry using fallback client and fresh URL
                self._retried_current = True
                self.play_index(
                    self._current_index,
                    force_refresh=True,
                    fallback_mode=True,
                    auto_skip=True,
                )
                return
            self._handle_track_failure(self._current_index, detail or "Stream playback error")

    def _on_mpv_pause_changed(self, paused: bool) -> None:
        self._is_paused = paused
        if self._is_playing:
            self.state_changed.emit("Paused" if paused else "Playing")

    def _on_mpv_buffering_changed(self, buffering: bool) -> None:
        if self._is_playing and not self._is_paused:
            self.state_changed.emit("Buffering…" if buffering else "Playing")

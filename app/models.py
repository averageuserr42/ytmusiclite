from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class RepeatMode(str, Enum):
    OFF = "off"
    ALL = "all"
    ONE = "one"

    def next(self) -> "RepeatMode":
        order = [RepeatMode.OFF, RepeatMode.ALL, RepeatMode.ONE]
        return order[(order.index(self) + 1) % len(order)]


@dataclass(slots=True)
class Track:
    video_id: str
    title: str
    artist: str = "Unknown"
    duration: int = 0  # seconds, 0 if unknown/live
    url: str = ""
    unavailable: bool = False
    unavailable_reason: str = ""

    def __post_init__(self) -> None:
        if not self.url and self.video_id:
            self.url = f"https://www.youtube.com/watch?v={self.video_id}"

    @property
    def duration_str(self) -> str:
        return format_duration(self.duration)

    def to_dict(self) -> dict[str, Any]:
        return {
            "video_id": self.video_id,
            "title": self.title,
            "artist": self.artist,
            "duration": self.duration,
            "url": self.url,
            "unavailable": self.unavailable,
            "unavailable_reason": self.unavailable_reason,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Track":
        return cls(
            video_id=str(data.get("video_id", "")),
            title=str(data.get("title", "Untitled")),
            artist=str(data.get("artist", "") or "YouTube"),
            duration=int(data.get("duration") or 0),
            url=str(data.get("url", "")),
            unavailable=bool(data.get("unavailable", False)),
            unavailable_reason=str(data.get("unavailable_reason", "") or ""),
        )


@dataclass(slots=True)
class Playlist:
    id: int
    name: str
    track_count: int = 0
    unavailable_count: int = 0
    is_system: bool = False
    tracks: list[Track] = field(default_factory=list)


def format_duration(seconds: float | int | None) -> str:
    if seconds is None or seconds <= 0:
        return "--:--"
    total = int(seconds)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"

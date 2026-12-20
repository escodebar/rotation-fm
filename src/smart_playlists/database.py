"""The SQLite file of raw playback events."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import os
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id      INTEGER PRIMARY KEY,
    time    TEXT NOT NULL,
    type    TEXT NOT NULL CHECK (type IN ('start', 'finish', 'interrupt')),
    file    TEXT NOT NULL,
    album   TEXT,
    track   TEXT,
    elapsed REAL
);
CREATE INDEX IF NOT EXISTS events_time ON events (time);
"""


@dataclass(frozen=True)
class Event:
    time: datetime  # timezone-aware, UTC
    type: str  # start | finish | interrupt
    file: str
    album: str | None
    track: str | None
    elapsed: float | None


def default_path():
    if path := os.environ.get("SMART_PLAYLISTS_DB"):
        return Path(path)
    data_home = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(data_home) / "smart-playlists" / "events.db"


def connect(path=None):
    path = Path(path) if path else default_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.executescript(SCHEMA)
    return connection


def record(connection, event):
    with connection:
        connection.execute(
            "INSERT INTO events (time, type, file, album, track, elapsed)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                event.time.isoformat(),
                event.type,
                event.file,
                event.album,
                event.track,
                event.elapsed,
            ),
        )


def events(connection):
    """All events, oldest first."""
    rows = connection.execute(
        "SELECT time, type, file, album, track, elapsed FROM events ORDER BY time, id"
    )
    for time, type_, file, album, track, elapsed in rows:
        yield Event(datetime.fromisoformat(time), type_, file, album, track, elapsed)

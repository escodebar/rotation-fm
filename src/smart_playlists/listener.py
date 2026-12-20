"""Follow MPD's player state and record raw playback events."""

from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import time

import mpd

from . import database, server
from .albums import album_key, tag
from .database import Event

log = logging.getLogger(__name__)

# A track counts as finished when it played to within this many seconds of its
# end (at most a quarter of the track, for very short tracks).
TOLERANCE = 5.0


@dataclass
class _Playing:
    id: str | None
    file: str
    album: str | None
    track: str | None
    duration: float | None
    elapsed: float  # seconds played, as of `at`
    at: datetime
    playing: bool
    started: bool  # whether a start event was recorded

    def estimate(self, now):
        if self.playing:
            return self.elapsed + (now - self.at).total_seconds()
        return self.elapsed

    def near_end(self, elapsed):
        if self.duration is None:
            return False
        return elapsed >= self.duration - min(TOLERANCE, self.duration / 4)


class Tracker:
    """Turn snapshots of MPD's player state into events.

    `update` is called with the state after every player change (and once at
    start-up). MPD does not report how far the previous track got once the next
    one plays, so it is estimated from the last snapshot and the time since.
    """

    def __init__(self):
        self.current = None

    def update(self, now, state, song, elapsed):
        """Return the events implied by the new state.

        state: 'play', 'pause' or 'stop'; song: MPD's currentsong (or None);
        elapsed: seconds into the current song (or None).
        """
        events = []
        if state == "stop" or not song:
            events += self._end(now)
            return events

        elapsed = elapsed or 0.0
        playing = state == "play"
        current = self.current
        if current and current.id == song.get("id") and current.file == song.get("file"):
            estimate = current.estimate(now)
            if elapsed + TOLERANCE < estimate and current.near_end(estimate):
                # The same track started over (repeat): the previous run finished.
                events += self._end(now)
                events += self._begin(now, song, elapsed, playing)
            else:  # pause, resume or seek within the track
                current.elapsed, current.at, current.playing = elapsed, now, playing
                if playing and not current.started:
                    current.started = True
                    events.append(self._event(now, "start", current, elapsed))
            return events

        events += self._end(now)
        events += self._begin(now, song, elapsed, playing)
        return events

    def _begin(self, now, song, elapsed, playing):
        duration = song.get("duration") or song.get("time")
        self.current = _Playing(
            id=song.get("id"),
            file=song["file"],
            album=album_key(song),
            track=tag(song, "track"),
            duration=float(duration) if duration else None,
            elapsed=elapsed,
            at=now,
            playing=playing,
            started=playing,
        )
        if playing:
            return [self._event(now, "start", self.current, elapsed)]
        return []

    def _end(self, now):
        current, self.current = self.current, None
        if not current or not current.started:
            return []
        elapsed = current.estimate(now)
        if current.near_end(elapsed):
            return [self._event(now, "finish", current, min(elapsed, current.duration))]
        return [self._event(now, "interrupt", current, elapsed)]

    @staticmethod
    def _event(now, type_, current, elapsed):
        return Event(now, type_, current.file, current.album, current.track, round(elapsed, 1))


def _snapshot(client):
    status = client.status()
    elapsed = status.get("elapsed")
    return status.get("state", "stop"), client.currentsong() or None, float(elapsed) if elapsed else None


def follow(client, tracker, emit, now=lambda: datetime.now(timezone.utc)):
    """Feed MPD's player changes to the tracker until the connection drops."""
    while True:
        for event in tracker.update(now(), *_snapshot(client)):
            emit(event)
        client.idle("player")


def run(connection=None, retry_seconds=10):
    """The long-running listener service."""
    connection = connection or database.connect()
    tracker = Tracker()

    def emit(event):
        log.info("%s %s", event.type, event.file)
        database.record(connection, event)

    while True:
        try:
            client = server.connect()
            log.info("connected to MPD")
            follow(client, tracker, emit)
        except (mpd.ConnectionError, OSError) as error:
            # MPD went away: close the current track by estimate, then retry.
            for event in tracker.update(datetime.now(timezone.utc), "stop", None, None):
                emit(event)
            log.warning("MPD unavailable (%s); retrying in %ss", error, retry_seconds)
            time.sleep(retry_seconds)

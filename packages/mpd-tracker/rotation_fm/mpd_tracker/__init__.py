"""MPD Tracker: follows MPD's player state and publishes what was
played as events."""

from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import os
import time

import mpd

from rotation_fm.events import Events

log = logging.getLogger(__name__)

# A track counts as finished when at most this many seconds of it were not
# listened to (timing jitter between MPD and this process); a tenth of the track
# for very short ones.
TOLERANCE = 1.0
RETRY_SECONDS = 10
# MPD's position further than this from where playing would have taken it: a seek.
SEEK_TOLERANCE = 2.0


def first(value):
    """MPD returns a list for tags with several values."""
    if isinstance(value, list):
        return value[0] if value else None
    return value


@dataclass
class Track:
    id: str | None  # MPD's queue id
    file: str
    musicbrainz_trackid: str | None
    duration: float | None
    listened: float = 0.0  # seconds actually played, excluding the running interval
    playing_since: datetime | None = None
    started: bool = False  # whether a start event was recorded
    position: float | None = None  # seconds into the track, as MPD last said
    position_at: datetime | None = None
    paused_since: datetime | None = None

    def listened_until(self, now):
        if self.playing_since is None:
            return self.listened
        return self.listened + (now - self.playing_since).total_seconds()

    def finished(self, now):
        if not self.duration:
            return False
        return self.listened_until(now) >= self.duration - min(TOLERANCE, self.duration / 10)


class Tracker:
    """Turn snapshots of MPD's player state into events.

    Listening time is counted on the clock while MPD is playing, so pausing or
    seeking forward does not add to it.
    """

    def __init__(self):
        self.current = None
        self.volume = None

    def update(self, now, state, song, elapsed=None, volume=None):
        """state: 'play', 'pause' or 'stop'; song: MPD's currentsong or None;
        elapsed: seconds into the track (MPD's status); volume: MPD's, or -1."""
        events = []
        if volume is not None and volume >= 0:
            if self.volume is not None and volume != self.volume:
                events.append({"time": now.isoformat(), "type": "changed volume", "from": self.volume, "to": volume})
            self.volume = volume
        same = (
            self.current is not None
            and song
            and self.current.id == song.get("id")
            and self.current.file == song.get("file")
        )
        if not same:
            events += self.close(now, "another track" if song and state != "stop" else "stopped")
            if song and state != "stop":
                duration = song.get("duration") or song.get("time")
                self.current = Track(
                    id=song.get("id"),
                    file=song["file"],
                    musicbrainz_trackid=first(song.get("musicbrainz_trackid")),
                    duration=float(duration) if duration else None,
                )
        track = self.current
        if track is None:
            return events
        if track.started and elapsed is not None and track.position is not None:
            expected = track.position
            if track.playing_since is not None:
                expected += (now - track.position_at).total_seconds()
            if abs(elapsed - expected) > SEEK_TOLERANCE:
                events.append(self.event(now, "jumped", track, **{"from": round(expected, 1), "to": round(elapsed, 1)}))
        position = round(elapsed if elapsed is not None else track.listened_until(now), 1)
        if state == "play":
            if track.paused_since is not None:
                paused = round((now - track.paused_since).total_seconds(), 1)
                events.append(self.event(now, "resumed", track, position=position, paused=paused))
                track.paused_since = None
            if track.playing_since is None:
                track.playing_since = now
            if not track.started:
                track.started = True
                events.append(self.event(now, "started", track))
        else:
            if state == "pause" and track.started and track.paused_since is None:
                events.append(self.event(now, "paused", track, position=position))
                track.paused_since = now
            track.listened = track.listened_until(now)
            track.playing_since = None
            if state == "stop":
                events += self.close(now, "stopped")
        if self.current is track and elapsed is not None:
            track.position, track.position_at = elapsed, now
        return events

    def close(self, now, reason="stopped"):
        track, self.current = self.current, None
        if track is None or not track.started:
            return []
        if track.finished(now):
            return [self.event(now, "finished", track)]
        return [self.event(now, "interrupted", track, reason=reason)]

    def lost(self, now):
        """MPD went away: close the current track; nothing is recorded until found()."""
        self.volume = None
        return self.close(now, "MPD went away") + [{"time": now.isoformat(), "type": "lost MPD"}]

    @staticmethod
    def found(now):
        return [{"time": now.isoformat(), "type": "found MPD"}]

    @staticmethod
    def event(now, type_, track, **more):
        return {
            "time": now.isoformat(),
            "type": type_,
            "file": track.file,
            "musicbrainz_trackid": track.musicbrainz_trackid,
            "listened": round(track.listened_until(now), 1),
            "duration": track.duration,
            **more,
        }


MPD = ("mpd", None, "mpd")  # MPD doesn't say who


def publish(events, tracked):
    """Publish what the tracker saw: its kind, when, and the rest as details."""
    for event in tracked:
        event = dict(event)
        kind, moment = event.pop("type"), datetime.fromisoformat(event.pop("time"))
        events.record(kind, actor=MPD, at=moment, **event)
        log.info("%s %s", kind, event.get("file") or "")


def connect():
    host = os.environ.get("MPD_HOST", "localhost")
    password = None
    if "@" in host and not host.startswith("@"):
        password, host = host.split("@", 1)
    client = mpd.MPDClient()
    client.connect(host, int(os.environ.get("MPD_PORT", "6600")))
    if password:
        client.password(password)
    return client


def now():
    """Local time, with its offset: events keep it."""
    return datetime.now(timezone.utc).astimezone()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("mpd").setLevel(logging.WARNING)
    events = Events("mpd-tracker")
    tracker = Tracker()
    connected = False
    while True:
        try:
            client = connect()
            log.info("connected to MPD")
            connected = True
            publish(events, tracker.found(now()))
            while True:
                status = client.status()
                elapsed = float(status["elapsed"]) if "elapsed" in status else None
                volume = int(status.get("volume", -1))
                publish(events, tracker.update(now(), status.get("state", "stop"), client.currentsong(),
                                            elapsed, volume))
                client.idle("player", "mixer")
        except (mpd.ConnectionError, OSError) as error:
            # MPD went away: close the current track, then retry.
            if connected:
                publish(events, tracker.lost(now()))
                connected = False
            log.warning("MPD unavailable (%s); retrying in %ss", error, RETRY_SECONDS)
            time.sleep(RETRY_SECONDS)

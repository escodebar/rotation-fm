"""Listening Tracker: follows MPD's player state and records events in the
listening history."""

from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.request import Request, urlopen
import json
import logging
import os
import time

import mpd

log = logging.getLogger(__name__)

# A track counts as finished when at most this many seconds of it were not
# listened to (timing jitter between MPD and this process); a tenth of the track
# for very short ones.
TOLERANCE = 1.0
RETRY_SECONDS = 10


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

    def update(self, now, state, song):
        """state: 'play', 'pause' or 'stop'; song: MPD's currentsong or None."""
        events = []
        same = (
            self.current is not None
            and song
            and self.current.id == song.get("id")
            and self.current.file == song.get("file")
        )
        if not same:
            events += self.close(now)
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
        if state == "play":
            if track.playing_since is None:
                track.playing_since = now
            if not track.started:
                track.started = True
                events.append(self.event(now, "start", track))
        else:
            track.listened = track.listened_until(now)
            track.playing_since = None
            if state == "stop":
                events += self.close(now)
        return events

    def close(self, now):
        track, self.current = self.current, None
        if track is None or not track.started:
            return []
        return [self.event(now, "finish" if track.finished(now) else "interrupt", track)]

    @staticmethod
    def event(now, type_, track):
        return {
            "time": now.isoformat(),
            "type": type_,
            "file": track.file,
            "musicbrainz_trackid": track.musicbrainz_trackid,
            "listened": round(track.listened_until(now), 1),
            "duration": track.duration,
        }


class History:
    """Sends events to the listening history; keeps them while it is away."""

    def __init__(self, url):
        self.url = url.rstrip("/") + "/events"
        self.pending = []

    def send(self, events):
        self.pending += events
        while self.pending:
            event = self.pending[0]
            request = Request(
                self.url,
                data=json.dumps(event).encode(),
                headers={"Content-Type": "application/json"},
            )
            try:
                urlopen(request, timeout=10).close()
            except OSError as error:
                log.warning("listening history unavailable (%s); %d event(s) pending",
                            error, len(self.pending))
                return
            log.info("%s %s", event["type"], event["file"])
            self.pending.pop(0)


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
    return datetime.now(timezone.utc)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("mpd").setLevel(logging.WARNING)
    history = History(os.environ.get("LISTENING_HISTORY_URL", "http://localhost:8737"))
    tracker = Tracker()
    while True:
        try:
            client = connect()
            log.info("connected to MPD")
            while True:
                status = client.status()
                history.send(tracker.update(now(), status.get("state", "stop"), client.currentsong()))
                client.idle("player")
        except (mpd.ConnectionError, OSError) as error:
            # MPD went away: close the current track, then retry.
            history.send(tracker.update(now(), "stop", None))
            log.warning("MPD unavailable (%s); retrying in %ss", error, RETRY_SECONDS)
            time.sleep(RETRY_SECONDS)

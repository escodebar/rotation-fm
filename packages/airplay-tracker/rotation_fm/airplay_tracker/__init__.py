"""AirPlay Tracker: follows what shairport-sync publishes (NATS subjects
`airplay.>`) and records the songs that played through AirPlay as events.
See README.md for what shairport-sync sends and how it's read."""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
import time

from rotation_fm.events import Broker, Events

log = logging.getLogger(__name__)

SUBJECTS = "airplay.>"
SONG = ("album", "artist", "genre", "title")  # with track_id, a song's block
NO_SONG = "0000000000000000"
EMPTY = "--"  # shairport-sync's "nothing"
RETRY_SECONDS = 10


@dataclass
class Song:
    track_id: str
    details: dict
    who: str
    listened: float = 0.0  # seconds played, excluding the running interval
    playing_since: datetime | None = None
    paused_since: datetime | None = None

    def listened_until(self, now):
        if self.playing_since is None:
            return self.listened
        return self.listened + (now - self.playing_since).total_seconds()


@dataclass
class Tracker:
    """Turn shairport-sync's messages, one field each, into events."""

    song: Song | None = None
    block: dict | None = None  # the song's fields arriving, from its track_id on
    dacp_id: str | None = None
    events: list = field(default_factory=list)

    def message(self, now, name, value):
        """One message: its field (`title`, `play_end`, ...) and value. Returns the events it completes."""
        value = value.strip()
        self.events = []
        if name == "dacp_id" and value != EMPTY:
            self.dacp_id = value
        elif name == "track_id":
            self.block = {"track_id": value}
        elif name in SONG and self.block is not None:
            self.block[name] = value
            if all(n in self.block for n in SONG):
                block, self.block = self.block, None
                self.arrived(now, block)
        elif name == "play_end":
            self.pause(now)
        return self.events

    def arrived(self, now, block):
        track_id, song = block.pop("track_id"), self.song
        if song is not None and track_id == song.track_id:
            if song.paused_since is not None:  # playing again, after a pause
                paused = round((now - song.paused_since).total_seconds(), 1)
                song.paused_since, song.playing_since = None, now
                self.record(now, "resumed", song, paused=paused)
            return  # otherwise the song playing, again
        if song is not None:
            if song.paused_since is not None:
                self.record(song.paused_since, "ended", song, reason="stopped")
            else:
                self.record(now, "ended", song, reason="another song" if track_id != NO_SONG else "stopped")
            self.song = None
        if track_id == NO_SONG:
            return
        details = {k: v for k, v in block.items() if v and v != EMPTY}
        who = f"airplay:{self.dacp_id}" if self.dacp_id else "airplay"
        self.song = Song(track_id, details, who, playing_since=now)
        self.record(now, "started", self.song)

    def pause(self, now):
        song = self.song
        if song is None or song.paused_since is not None:
            return
        song.listened, song.playing_since, song.paused_since = song.listened_until(now), None, now
        self.record(now, "paused", song)

    def record(self, now, kind, song, **more):
        details = dict(song.details)
        if kind == "ended":
            details["listened"] = round(song.listened_until(now), 1)
        self.events.append({"time": now, "kind": kind, "who": song.who, "details": {**details, **more}})


def publish(events, tracked):
    for event in tracked:
        events.record(event["kind"], actor=(event["who"], None, "airplay"), at=event["time"], **event["details"])
        log.info("%s %s", event["kind"], event["details"].get("title") or "")


def now():
    """Local time, with its offset: events keep it."""
    return datetime.now(timezone.utc).astimezone()


async def follow(broker, events, tracker=None, ready=None):
    """Listen on airplay.> until cancelled; reconnects by itself."""
    import nats

    tracker = tracker or Tracker()

    async def received(msg):
        name = msg.subject.split(".", 1)[1]
        publish(events, tracker.message(now(), name, msg.data.decode("utf-8", "replace")))

    async def disconnected():
        log.warning("NATS went away; nothing from AirPlay arrives until it's back")

    client = await nats.connect(broker.nats, user=broker.user, password=broker.password(),
                                max_reconnect_attempts=-1, reconnect_time_wait=RETRY_SECONDS,
                                disconnected_cb=disconnected)
    try:
        await client.subscribe(SUBJECTS, cb=received)
        log.info("listening on %s", SUBJECTS)
        if ready is not None:
            ready.set()
        await asyncio.Event().wait()
    finally:
        await client.close()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    events = Events("airplay-tracker")
    while True:
        try:
            asyncio.run(follow(Broker.from_environ(), events))
        except KeyboardInterrupt:
            return
        except Exception as error:  # NATS not there yet: try again
            log.warning("NATS unavailable (%s); retrying in %ss", error, RETRY_SECONDS)
            time.sleep(RETRY_SECONDS)

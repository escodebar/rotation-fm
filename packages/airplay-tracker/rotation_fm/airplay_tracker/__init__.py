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
EMPTY = "--"  # shairport-sync's "nothing"
PAUSE = 5.0  # seconds: a stream back sooner (some skips restart it) isn't a pause
RETRY_SECONDS = 10


@dataclass
class Song:
    identity: object  # what tells it from the next song: the reader decides
    details: dict
    device: str | None
    who: str
    who_name: str | None
    listened: float = 0.0  # seconds played, excluding the running interval
    playing_since: datetime | None = None
    paused_since: datetime | None = None  # its stream ended then

    def listened_until(self, now):
        if self.playing_since is None:
            return self.listened
        return self.listened + (now - self.playing_since).total_seconds()


@dataclass
class Songs:
    """What played, whatever the AirPlay version: a reader tells it which song
    plays, when the stream ends, and which device plays. Returns events."""

    song: Song | None = None
    device_id: str | None = None
    device_name: str | None = None
    events: list = field(default_factory=list)

    def playing(self, now, identity, details):
        """A song's information arrived; identity None: no song."""
        song = self.song
        if song is not None and identity == song.identity:
            if song.paused_since is not None:  # its stream is back
                paused = (now - song.paused_since).total_seconds()
                if paused > PAUSE:
                    self.record(song.paused_since, "paused", song)
                    self.record(now, "resumed", song, paused=round(paused, 1))
                song.paused_since, song.playing_since = None, now
            return
        if song is not None:
            if song.paused_since is not None:
                stopped = (now - song.paused_since).total_seconds() > PAUSE
                self.end(song.paused_since, "stopped" if stopped else "another song")
            else:
                self.end(now, "another song" if identity is not None else "stopped")
        if identity is None:
            return
        who = f"airplay:{self.device_id}" if self.device_id else "airplay"
        self.song = Song(identity, details, self.device_id, who, self.device_name, playing_since=now)
        self.record(now, "started", self.song)

    def stream_ended(self, now):
        song = self.song
        if song is not None and song.paused_since is None:
            song.listened, song.playing_since, song.paused_since = song.listened_until(now), None, now

    def device(self, now, device_id, name=None):
        """Which device plays; another one than the paused song's ends it."""
        self.device_id, self.device_name = device_id, name
        song = self.song
        if song is not None and song.paused_since is not None and song.device != device_id:
            self.end(song.paused_since, "stopped")

    def end(self, at, reason):
        song, self.song = self.song, None
        self.record(at, "ended", song, listened=round(song.listened_until(at), 1), reason=reason)

    def record(self, at, kind, song, **more):
        self.events.append({"time": at, "kind": kind, "who": song.who, "who_name": song.who_name,
                            "details": {**song.details, **more}})

    def take(self):
        events, self.events = self.events, []
        return events


def known(value):
    value = value.strip()
    return value if value and value != EMPTY else None


class AirPlay1:
    """AirPlay 1: songs are blocks from a track_id on; the device is its DACP id."""

    FIELDS = ("album", "artist", "genre", "title")
    NO_SONG = "0000000000000000"

    def __init__(self, songs=None):
        self.songs = songs or Songs()
        self.block = None

    def message(self, now, name, value):
        songs = self.songs
        if name == "dacp_id" and known(value):
            songs.device(now, known(value))
        elif name == "track_id":
            self.block = {"track_id": value.strip()}
        elif name in self.FIELDS and self.block is not None:
            self.block[name] = value
            if all(n in self.block for n in self.FIELDS):
                block, self.block = self.block, None
                track_id = block.pop("track_id")
                details = {k: known(v) for k, v in block.items() if known(v)}
                songs.playing(now, track_id if track_id != self.NO_SONG else None, details)
        elif name == "play_end":
            songs.stream_ended(now)
        return songs.take()


class AirPlay2:
    """AirPlay 2: songs are album, title and artist, in any order; the device
    is its id and name."""

    FIELDS = ("album", "artist", "title")

    def __init__(self, songs=None):
        self.songs = songs or Songs()
        self.block = {}
        self.name = self.device_id = None

    def message(self, now, name, value):
        songs = self.songs
        if name in self.FIELDS:
            if name in self.block:  # a field again before the others: a new block
                self.block = {}
            self.block[name] = value
            if len(self.block) == len(self.FIELDS):
                block, self.block = self.block, {}
                details = {k: known(v) for k, v in block.items() if known(v)}
                identity = (details.get("title"), details.get("artist"), details.get("album"))
                songs.playing(now, identity if details else None, details)
        elif name == "client_name":
            self.name = known(value)
            if self.device_id:
                songs.device(now, self.device_id, self.name)
        elif name == "client_device_id" and known(value):
            self.device_id = known(value)
            songs.device(now, self.device_id, self.name)
        elif name == "play_end":
            songs.stream_ended(now)
        return songs.take()


READERS = {1: AirPlay1, 2: AirPlay2}


def publish(events, tracked):
    for event in tracked:
        events.record(event["kind"], actor=(event["who"], event["who_name"], "airplay"), at=event["time"],
                      **event["details"])
        log.info("%s %s", event["kind"], event["details"].get("title") or "")


def now():
    """Local time, with its offset: events keep it."""
    return datetime.now(timezone.utc).astimezone()


async def follow(broker, events, reader, ready=None):
    """Listen on airplay.> until cancelled, reading with reader (AirPlay1(), AirPlay2()); reconnects by itself."""
    import nats

    tracker = reader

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


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(prog="airplay-tracker", description="Record what plays through AirPlay.")
    parser.add_argument("--airplay", type=int, choices=sorted(READERS), default=1,
                        help="the AirPlay version shairport-sync runs (default 1)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    events = Events("airplay-tracker")
    reader = READERS[args.airplay]()
    log.info("reading AirPlay %s", args.airplay)
    while True:
        try:
            asyncio.run(follow(Broker.from_environ(), events, reader))
        except KeyboardInterrupt:
            return
        except Exception as error:  # NATS not there yet: try again
            log.warning("NATS unavailable (%s); retrying in %ss", error, RETRY_SECONDS)
            time.sleep(RETRY_SECONDS)

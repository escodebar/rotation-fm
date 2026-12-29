"""What every component's tests share.

A real NATS, with JetStream, MQTT and the stream: start one per test session,
empty it before each test.

    with Broker(tmp_path) as broker:
        environ = broker.environ  # ROTATION_FM_MQTT and ROTATION_FM_NATS

Tiny albums that really play, made with `flac` (which must be on PATH), and
covers that tell them apart:

    album(music, "Metronomy", "Love Letters", tracks=3, cover=png(200, 0, 0))
    track(folder / "Bonus.flac", "Metronomy", "Love Letters", 3)
"""

import asyncio
import json
import os
import socket
import struct
import subprocess
import time
import zlib
from pathlib import Path

from rotation_fm import events


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Broker:
    def __init__(self, directory, users=None):
        """users: [{"user": ..., "password": ...}] if NATS asks for one."""
        self.directory = Path(directory)
        self.port, self.mqtt_port = free_port(), free_port()
        self.users = users
        self.environ = {"ROTATION_FM_NATS": f"nats://127.0.0.1:{self.port}",
                        "ROTATION_FM_MQTT": f"mqtt://127.0.0.1:{self.mqtt_port}"}

    def start(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        config = {"server_name": "rotation-fm-test", "host": "127.0.0.1", "port": self.port,
                  "jetstream": {"store_dir": str(self.directory / "jetstream")},
                  "mqtt": {"host": "127.0.0.1", "port": self.mqtt_port}}
        if self.users:
            config["authorization"] = {"users": self.users}
        (self.directory / "nats.conf").write_text(json.dumps(config))
        self.log = open(self.directory / "nats.log", "w")
        self.process = subprocess.Popen(["nats-server", "-c", str(self.directory / "nats.conf")],
                                        stdout=self.log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 10
        while not self.listening():
            if time.monotonic() > deadline or self.process.poll() is not None:
                raise RuntimeError(f"NATS didn't start: {(self.directory / 'nats.log').read_text()}")
            time.sleep(0.05)
        return self

    def listening(self):
        for port in (self.port, self.mqtt_port):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            except OSError:
                return False
        return True

    def stop(self):
        self.process.terminate()
        self.process.wait(10)
        self.log.close()

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

    def setup(self, environ=None):
        return events.setup({**self.environ, **(environ or {})})

    def empty(self, environ=None):
        """A fresh stream for the next test."""
        asyncio.run(self._empty(events.Broker.from_environ({**self.environ, **(environ or {})})))
        self.setup(environ)

    @staticmethod
    async def _empty(broker):
        from nats.js.errors import NotFoundError

        client = await events.connect(broker)
        try:
            await client.jetstream().delete_stream(events.STREAM)
        except NotFoundError:
            pass
        finally:
            await client.close()

    def read(self, app=None):
        return events.read(app=app, environ=self.environ)


# --- Albums ------------------------------------------------------------------

def png(red, green, blue, size=8):
    """A real PNG of one color: covers that tell albums apart."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + bytes([red, green, blue]) * size for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def track(path, artist, album, number, *, total=None, seconds=1, noise=False, picture=None):
    """One FLAC track, 16-bit mono at 8 kHz, tagged as beets and MPD read it.

    Silence by default. With noise=True, random audio without padding: like
    real music, the audio fills the file, so damage and cuts hit the audio
    (silence would leave mostly metadata). picture: a PNG embedded in the file.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tags = [f"--tag=ARTIST={artist}", f"--tag=ALBUMARTIST={artist}", f"--tag=ALBUM={album}",
            f"--tag=TITLE=Track {number}", f"--tag=TRACKNUMBER={number}"]
    if total:
        tags.append(f"--tag=TRACKTOTAL={total}")
    size = 2 * 8000 * seconds
    options = ["--no-padding"] if noise else []
    image = path.with_name(f".{path.name}.png")
    if picture:
        image.write_bytes(picture)
        options.append(f"--picture={image}")
    try:
        subprocess.run(
            ["flac", "--silent", "--force-raw-format", "--endian=little", "--sign=signed",
             "--channels=1", "--bps=16", "--sample-rate=8000", *options, *tags, "-o", str(path), "-"],
            input=os.urandom(size) if noise else bytes(size), check=True,
        )
    finally:
        image.unlink(missing_ok=True)
    return path


def album(directory, artist, title, tracks=2, *, total=None, seconds=1, noise=False,
          cover=None, embedded=None):
    """An album in directory/artist/title: tracks named "01 Track 1.flac", ...

    cover: a PNG as cover.png in the folder; embedded: one in every file.
    Returns the tracks' paths.
    """
    folder = Path(directory) / artist / title
    paths = [track(folder / f"{n:02} Track {n}.flac", artist, title, n, total=total,
                   seconds=seconds, noise=noise, picture=embedded)
             for n in range(1, tracks + 1)]
    if cover:
        (folder / "cover.png").write_bytes(cover)
    return paths


class FileStream:
    """The stream in a file, standing in for NATS (ROTATION_FM_EVENTS_FILE):
    the same reading, emptying and going away as a Broker."""

    def __init__(self, path):
        self.path = Path(path)
        self.environ = {"ROTATION_FM_EVENTS_FILE": str(self.path)}

    def setup(self, environ=None):
        return events.setup({**self.environ, **(environ or {})})

    def empty(self, environ=None):
        self.path.unlink(missing_ok=True)
        self.setup(environ)

    def read(self, app=None):
        return events.read(app=app, environ=self.environ)

    def away(self, monkeypatch):
        """No stream to be reached, for this test."""
        monkeypatch.setenv("ROTATION_FM_EVENTS_FILE", str(self.path.parent / "nowhere" / "stream.jsonl"))


def _away(broker, monkeypatch):
    """No NATS to be reached, for this test: nothing listens on port 9."""
    monkeypatch.setenv("ROTATION_FM_MQTT", "mqtt://127.0.0.1:9")
    monkeypatch.setenv("ROTATION_FM_NATS", "nats://127.0.0.1:9")


Broker.away = _away


def real():
    """Whether the tests run against the real thing (ROTATION_FM_TESTS=real)."""
    return os.environ.get("ROTATION_FM_TESTS", "").lower() == "real"


# Fixtures for a component's tests: `from rotation_fm.events.testing import nats, broker`
# in its conftest.py, then ask for `broker` (or make it autouse there).
try:
    import pytest
except ImportError:  # not testing
    pass
else:
    @pytest.fixture(scope="session")
    def nats(tmp_path_factory):
        """One real NATS for the whole test session."""
        with Broker(tmp_path_factory.mktemp("nats")) as broker:
            yield broker

    def _use(stream, monkeypatch):
        stream.empty()
        for name, value in stream.environ.items():
            monkeypatch.setenv(name, value)
        return stream

    @pytest.fixture
    def broker(request, tmp_path, monkeypatch):
        """An empty event stream, where this process and the commands it runs
        publish: a file, or with ROTATION_FM_TESTS=real a real NATS. Both have
        read(app), empty() and away(monkeypatch)."""
        if real():
            return _use(request.getfixturevalue("nats"), monkeypatch)
        return _use(FileStream(tmp_path / "stream.jsonl"), monkeypatch)

    @pytest.fixture
    def nats_broker(nats, monkeypatch):
        """A real NATS with an empty stream, whatever ROTATION_FM_TESTS says:
        for the tests of the code that talks to NATS."""
        return _use(nats, monkeypatch)

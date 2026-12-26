"""A real MPD for dj's tests: its own process, silent output, tiny albums.

dj's behavior depends on how MPD keeps its queue (played tracks stay in it),
so the tests run against MPD itself rather than an imitation of it.
"""

import shutil
import socket
import struct
import zlib
import subprocess
import time
from pathlib import Path

import mpd
import pytest

from oldaq.music.events.testing import broker, nats  # noqa: F401

TRACK_SECONDS = 1

# Album title -> (album artist, number of tracks)
ALBUMS = {
    "Love Letters": ("Metronomy", 3),
    "The English Riviera": ("Metronomy", 3),
    "Summer 08": ("Metronomy", 2),
    "Night Thoughts": ("Suede", 2),
    "Night Moves": ("Bob Seger", 2),
}


def png(red, green, blue, size=8):
    """A real PNG of one color: covers that tell albums apart."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + bytes([red, green, blue]) * size for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


# Covers: one as an image in the album's folder, one embedded in the files.
FOLDER_COVER = ("Love Letters", png(200, 0, 0))
EMBEDDED_COVER = ("Night Thoughts", png(0, 0, 200))


def make_album(directory, artist, album, tracks):
    folder = directory / artist / album
    folder.mkdir(parents=True)
    silence = bytes(2 * 8000 * TRACK_SECONDS)  # 16-bit mono at 8 kHz
    for n in range(1, tracks + 1):
        subprocess.run(
            ["flac", "--silent", "--force-raw-format", "--endian=little", "--sign=signed",
             "--channels=1", "--bps=16", "--sample-rate=8000",
             f"--tag=ARTIST={artist}", f"--tag=ALBUMARTIST={artist}", f"--tag=ALBUM={album}",
             f"--tag=TITLE=Track {n}", f"--tag=TRACKNUMBER={n}",
             "-o", str(folder / f"{n:02} Track {n}.flac"), "-"],
            input=silence, check=True,
        )
    if album == FOLDER_COVER[0]:
        (folder / "cover.png").write_bytes(FOLDER_COVER[1])
    if album == EMBEDDED_COVER[0]:
        (folder / "embedded.png").write_bytes(EMBEDDED_COVER[1])
        for track in sorted(folder.glob("*.flac")):
            subprocess.run(["metaflac", f"--import-picture-from={folder / 'embedded.png'}", str(track)], check=True)
        (folder / "embedded.png").unlink()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def mpd_server(tmp_path_factory):
    for tool in ("mpd", "flac"):
        if not shutil.which(tool):
            pytest.skip(f"{tool} is not installed")
    root = tmp_path_factory.mktemp("mpd")
    music = root / "music"
    for album, (artist, tracks) in ALBUMS.items():
        make_album(music, artist, album, tracks)
    port = free_port()
    config = root / "mpd.conf"
    config.write_text(f"""
music_directory "{music}"
db_file "{root / 'database'}"
bind_to_address "127.0.0.1"
port "{port}"
zeroconf_enabled "no"
audio_output {{
  type "null"
  name "silence"
  mixer_type "software"
}}
""")
    process = subprocess.Popen(["mpd", "--no-daemon", "--stderr", str(config)],
                               stdout=subprocess.DEVNULL, stderr=(root / "log").open("w"))
    # Wait for MPD to accept connections.
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            break
        except OSError:
            if process.poll() is not None:
                pytest.fail("MPD did not start:\n" + (root / "log").read_text())
            time.sleep(0.1)
    # With a new database, the first scan finishes after the port opens.
    client = mpd.MPDClient()
    client.connect("127.0.0.1", port)
    while int(client.stats()["albums"]) < len(ALBUMS):
        time.sleep(0.1)
    client.disconnect()
    yield port
    process.terminate()
    process.wait()


@pytest.fixture(autouse=True)
def events_in_a_temporary_folder(tmp_path, monkeypatch, broker):
    """dj publishes what it does: to a NATS of the tests' own, never the real
    one, with unsent events in a temporary folder."""
    monkeypatch.setenv("DJ_STATE", str(tmp_path / "dj-state"))
    for name in ("DJ_WHO", "DJ_WHO_NAME", "DJ_VIA", "DJ_EVENTS"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def client(mpd_server):
    """A connection to MPD, with an empty queue and nothing playing."""
    client = mpd.MPDClient()
    client.connect("127.0.0.1", mpd_server)
    client.stop()
    client.clear()
    client.random(0)
    client.single(0)
    client.consume(0)
    client.setvol(100)
    yield client
    client.stop()
    client.clear()
    client.disconnect()


def wait_until_stopped(client, timeout=15):
    deadline = time.monotonic() + timeout
    while client.status()["state"] != "stop":
        if time.monotonic() > deadline:
            raise AssertionError("MPD kept playing")
        time.sleep(0.1)


def queued_albums(client):
    """The queue as a list of album titles, one entry per run of tracks."""
    albums = []
    for song in client.playlistinfo():
        if not albums or albums[-1] != song["album"]:
            albums.append(song["album"])
    return albums


def current_album(client):
    return client.currentsong().get("album")

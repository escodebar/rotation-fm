"""A real MPD for dj's tests: its own process, silent output, tiny albums.

dj's behavior depends on how MPD keeps its queue (played tracks stay in it),
so the tests run against MPD itself rather than an imitation of it.
"""

import shutil
import socket
import subprocess
import time
from pathlib import Path

import mpd
import pytest

TRACK_SECONDS = 1

# Album title -> (album artist, number of tracks)
ALBUMS = {
    "Love Letters": ("Metronomy", 3),
    "The English Riviera": ("Metronomy", 3),
    "Summer 08": ("Metronomy", 2),
    "Night Thoughts": ("Suede", 2),
    "Night Moves": ("Bob Seger", 2),
}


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

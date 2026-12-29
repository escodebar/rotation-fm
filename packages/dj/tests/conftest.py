"""An MPD for dj's tests, with tiny albums: the fake (fake_mpd.py) by
default, a real one (its own process, silent output) with
ROTATION_FM_TESTS=real.

dj's behavior depends on how MPD keeps its queue (played tracks stay in it):
the fake must behave like MPD, and the real runs check that it does.
"""

import shutil
import socket
import subprocess
import time
from pathlib import Path

import mpd
import pytest

from fake_mpd import FakeMPD
from rotation_fm.events.testing import album, broker, nats, png, real  # noqa: F401

TRACK_SECONDS = 1

# Album title -> (album artist, number of tracks)
ALBUMS = {
    "Love Letters": ("Metronomy", 3),
    "The English Riviera": ("Metronomy", 3),
    "Summer 08": ("Metronomy", 2),
    "Night Thoughts": ("Suede", 2),
    "Night Moves": ("Bob Seger", 2),
}


# Covers: one as an image in the album's folder, one embedded in the files.
FOLDER_COVER = ("Love Letters", png(200, 0, 0))
EMBEDDED_COVER = ("Night Thoughts", png(0, 0, 200))


def make_album(directory, artist, title, tracks):
    album(directory, artist, title, tracks, seconds=TRACK_SECONDS,
          cover=FOLDER_COVER[1] if title == FOLDER_COVER[0] else None,
          embedded=EMBEDDED_COVER[1] if title == EMBEDDED_COVER[0] else None)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def mpd_server(tmp_path_factory):
    """MPD's port on 127.0.0.1."""
    for tool in ("mpd", "flac") if real() else ("flac",):
        if not shutil.which(tool):
            pytest.skip(f"{tool} is not installed")
    root = tmp_path_factory.mktemp("mpd")
    music = root / "music"
    for album, (artist, tracks) in ALBUMS.items():
        make_album(music, artist, album, tracks)
    if not real():
        with FakeMPD(music) as fake:
            yield fake.port
        return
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

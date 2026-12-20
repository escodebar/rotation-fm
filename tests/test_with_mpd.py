"""End to end against a real MPD with silent audio files.

Skipped when `mpd` or `ffmpeg` is not installed.
"""

import shutil
import socket
import subprocess
import threading
import time

import mpd
import pytest

from smart_playlists import database, listener, playlists, server

pytestmark = [
    pytest.mark.mpd,
    pytest.mark.skipif(
        not (shutil.which("mpd") and shutil.which("ffmpeg")), reason="needs mpd and ffmpeg"
    ),
]

SECONDS = 2  # length of each generated track


def make_track(path, album, track, tracks):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
         "-t", str(SECONDS), "-metadata", f"album={album}", "-metadata", "album_artist=Artist",
         "-metadata", f"track={track}/{tracks}", str(path)],
        check=True,
    )


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def mpd_server(tmp_path, monkeypatch):
    music = tmp_path / "music"
    for album in ("A", "B"):
        for track in (1, 2):
            make_track(music / album / f"{track}.flac", album, track, 2)
    (tmp_path / "playlists").mkdir()
    port = free_port()
    config = tmp_path / "mpd.conf"
    config.write_text(f"""
music_directory "{music}"
playlist_directory "{tmp_path / 'playlists'}"
db_file "{tmp_path / 'db'}"
bind_to_address "127.0.0.1"
port "{port}"
audio_output {{
  type "null"
  name "null"
  sync "yes"
}}
""")
    process = subprocess.Popen(["mpd", "--no-daemon", str(config)], stderr=subprocess.DEVNULL)
    monkeypatch.setenv("MPD_HOST", "127.0.0.1")
    monkeypatch.setenv("MPD_PORT", str(port))
    client = mpd.MPDClient()
    for _ in range(50):
        try:
            client.connect("127.0.0.1", port)
            break
        except OSError:
            time.sleep(0.1)
    client.update()
    while "updating_db" in client.status():
        time.sleep(0.1)
    yield client
    process.terminate()
    process.wait()


@pytest.fixture
def recorded(mpd_server, tmp_path):
    """Run the listener in the background; yields the database connection."""
    path = tmp_path / "events.db"

    def follow():
        connection = database.connect(path)
        client = server.connect()  # from MPD_HOST / MPD_PORT, like the real listener
        try:
            listener.follow(client, listener.Tracker(), lambda e: database.record(connection, e))
        except (mpd.ConnectionError, OSError):
            pass

    threading.Thread(target=follow, daemon=True).start()
    time.sleep(0.5)
    return database.connect(path)


def wait_until_stopped(client, timeout=20):
    deadline = time.time() + timeout
    while client.status()["state"] != "stop":
        assert time.time() < deadline, "playback did not end"
        time.sleep(0.2)
    time.sleep(0.5)  # let the listener record the last event


def test_a_fully_played_album_is_recorded_and_ends_up_in_top_10(mpd_server, recorded):
    mpd_server.add("A")
    mpd_server.play(0)
    wait_until_stopped(mpd_server)

    events = [(e.type, e.file) for e in database.events(recorded)]
    assert events == [
        ("start", "A/1.flac"), ("finish", "A/1.flac"),
        ("start", "A/2.flac"), ("finish", "A/2.flac"),
    ]

    result = playlists.update(mpd_server, recorded)
    assert result["Top 10"] == ["A/1.flac", "A/2.flac"]
    assert result["To Discover"] == ["B/1.flac", "B/2.flac"]  # added now, never played
    saved = mpd_server.listplaylist("Top 10")
    assert saved == ["A/1.flac", "A/2.flac"]


def test_switching_albums_midway_is_a_skip(mpd_server, recorded):
    mpd_server.add("A")
    mpd_server.add("B")
    mpd_server.play(0)
    time.sleep(0.5)
    mpd_server.play(2)  # B/1, while A/1 is still playing
    wait_until_stopped(mpd_server)

    result = playlists.update(mpd_server, recorded)
    assert result["To Refurbish"] == ["A/1.flac", "A/2.flac"]
    assert result["Top 10"] == ["B/1.flac", "B/2.flac"]


def test_empty_playlists_are_removed(mpd_server, recorded):
    playlists.update(mpd_server, recorded)
    names = {p["playlist"] for p in mpd_server.listplaylists()}
    assert "To Discover" in names
    assert "Top 10" not in names

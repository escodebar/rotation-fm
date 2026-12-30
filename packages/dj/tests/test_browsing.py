"""dj status, albums and queue --now / --artist: what the Telegram player uses."""

import json
import subprocess
import sys
import time

import pytest
from conftest import current_album, queued_albums

from rotation_fm import dj


def album(artist, title):
    return {"artist": artist, "album": title}


def test_status_when_stopped(client, capsys):
    dj.print_status(client)

    assert capsys.readouterr().out == "Stopped\n"


def test_status_names_the_album_and_the_next_one(client, capsys):
    dj.queue(client, "Love Letters")
    dj.queue(client, "Summer 08")
    capsys.readouterr()

    dj.print_status(client)

    assert capsys.readouterr().out == "Playing Metronomy - Love Letters\nNext: Metronomy - Summer 08\n"


def test_status_of_the_last_album_has_no_next(client):
    dj.queue(client, "Love Letters")
    client.pause(1)

    current = dj.status(client)
    assert current.pop("track")["number"] == 1
    assert current == {"state": "pause", "album": album("Metronomy", "Love Letters"), "next": None, "volume": 100,
                       "playlists": []}


def test_status_lists_the_playlists_holding_the_album_playing(client):
    for playlist, titles in {"Top 10": ["Love Letters"], "Keepers": ["Summer 08", "Love Letters"],
                             "Second Chance": ["Summer 08"]}.items():
        for title in titles:
            client.playlistadd(playlist, f"Metronomy/{title}/01 Track 1.flac")
    dj.queue(client, "Love Letters")
    client.next()  # the album, not only its first track

    assert dj.status(client)["playlists"] == ["Keepers", "Top 10"]


def test_status_has_the_track_playing(client):
    dj.queue(client, "Love Letters")
    client.next()

    track = dj.status(client)["track"]

    assert track["number"] == 2 and track["file"].startswith("Metronomy/Love Letters/")
    assert track["title"]


def test_status_follows_album_changes_but_not_track_changes(client, mpd_server, monkeypatch):
    monkeypatch.setenv("MPD_HOST", "127.0.0.1")
    monkeypatch.setenv("MPD_PORT", str(mpd_server))
    dj.queue(client, "Summer 08")  # two tracks of a second each
    follow = subprocess.Popen([sys.executable, "-m", "rotation_fm.dj", "status", "--json", "--follow"],
                              stdout=subprocess.PIPE, text=True)
    try:
        first = json.loads(follow.stdout.readline())
        dj.queue(client, "Night Thoughts")  # changes what's next
        second = json.loads(follow.stdout.readline())
        third = json.loads(follow.stdout.readline())  # Summer 08 ends after 2 tracks
    finally:
        follow.terminate()

    assert first["album"] == album("Metronomy", "Summer 08") and first["next"] is None
    assert second["album"] == album("Metronomy", "Summer 08") and second["next"] == album("Suede", "Night Thoughts")
    assert third["album"] == album("Suede", "Night Thoughts")


def test_albums_lists_the_library_by_artist(client, capsys):
    dj.albums(client)

    assert capsys.readouterr().out.splitlines() == [
        "Bob Seger - Night Moves",
        "Metronomy - Love Letters",
        "Metronomy - Summer 08",
        "Metronomy - The English Riviera",
        "Suede - Night Thoughts",
    ]


def test_queue_now_skips_to_the_album_and_the_rest_goes_on(client, capsys):
    dj.queue(client, "Love Letters")
    dj.queue(client, "Summer 08")
    capsys.readouterr()

    dj.queue(client, "Night Thoughts", now=True)

    assert current_album(client) == "Night Thoughts"
    assert client.currentsong()["track"] == "1"
    assert queued_albums(client) == ["Love Letters", "Night Thoughts", "Summer 08"]
    assert capsys.readouterr().out == "Playing Suede - Night Thoughts\n"


def test_queue_with_an_artist_picks_among_shared_titles(client):
    # "Night" matches Night Moves and Night Thoughts.
    with pytest.raises(SystemExit):
        dj.queue(client, "Night")

    dj.queue(client, "Night", artist="Suede")

    assert current_album(client) == "Night Thoughts"


def test_status_asks_mpd_for_its_state_once(client):
    # Regression: the music started between two questions to MPD, and
    # status said "stop" with an album, which the Telegram player can't show.
    dj.queue(client, "Love Letters")
    client.stop()

    class StartsMeanwhile:
        """MPD as it starts playing right after the first question."""

        def __init__(self):
            self.asked = 0

        def status(self):
            self.asked += 1
            if self.asked == 2:
                client.play()
            return client.status()

        def __getattr__(self, name):
            return getattr(client, name)

    assert dj.status(StartsMeanwhile()) == {"state": "stop", "album": None, "next": None, "volume": 100,
                                            "track": None, "playlists": []}


@pytest.mark.parametrize("command", ["import", "pending", "resolve"])
def test_dj_plays_and_leaves_the_library_to_the_librarian(command):
    with pytest.raises(SystemExit) as refused:
        dj.main([command])

    assert refused.value.code == 2  # argparse: no such command

"""dj queue: an album goes after the current one, or plays right away."""

import pytest
from conftest import current_album, queued_albums, wait_until_stopped

from oldaq.music import dj


def test_plays_the_album_right_away_when_nothing_plays(client, capsys):
    dj.queue(client, "Love Letters")

    assert client.status()["state"] == "play"
    assert queued_albums(client) == ["Love Letters"]
    assert capsys.readouterr().out == "Playing Metronomy - Love Letters\n"


def test_an_album_played_through_does_not_play_again(client):
    # Regression: MPD keeps played tracks in its queue. Queuing the next
    # album put it in front of them, and the old album played once more.
    dj.queue(client, "Love Letters")
    wait_until_stopped(client)

    dj.queue(client, "The English Riviera")

    assert queued_albums(client) == ["The English Riviera"]
    wait_until_stopped(client)
    assert queued_albums(client) == ["The English Riviera"]


def test_after_stopping_mid_album_the_queued_album_plays(client):
    # A stopped MPD still points at its song: that's not "playing".
    dj.queue(client, "Love Letters")
    client.stop()

    dj.queue(client, "Summer 08")

    assert client.status()["state"] == "play"
    assert queued_albums(client) == ["Summer 08"]


def test_while_playing_the_album_goes_after_the_current_one(client, capsys):
    dj.queue(client, "Love Letters")
    client.findadd("album", "Summer 08")  # the rest of a playlist
    capsys.readouterr()

    dj.queue(client, "Night Thoughts")

    assert queued_albums(client) == ["Love Letters", "Night Thoughts", "Summer 08"]
    assert current_album(client) == "Love Letters"
    assert client.status()["state"] == "play"
    assert capsys.readouterr().out == "Up next: Suede - Night Thoughts\n"


def test_while_paused_the_album_goes_after_the_current_one(client):
    dj.queue(client, "Love Letters")
    client.pause(1)

    dj.queue(client, "Night Thoughts")

    assert queued_albums(client) == ["Love Letters", "Night Thoughts"]
    assert client.status()["state"] == "pause"


def test_finds_the_album_by_part_of_its_title(client):
    dj.queue(client, "riviera")

    assert queued_albums(client) == ["The English Riviera"]


def test_refuses_a_title_that_matches_several_albums(client):
    with pytest.raises(SystemExit) as error:
        dj.queue(client, "night")

    assert "Bob Seger - Night Moves" in str(error.value)
    assert "Suede - Night Thoughts" in str(error.value)
    assert queued_albums(client) == []


def test_refuses_a_title_that_matches_nothing(client):
    with pytest.raises(SystemExit, match="no album matches 'Discovery'"):
        dj.queue(client, "Discovery")

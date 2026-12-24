"""dj skip: jump to the first track of the next album."""

import pytest
from conftest import current_album

from oldaq.music import dj


def test_jumps_to_the_first_track_of_the_next_album(client):
    client.findadd("album", "Love Letters")
    client.findadd("album", "Summer 08")
    client.play(1)  # in the middle of Love Letters

    dj.skip(client)

    assert current_album(client) == "Summer 08"
    assert client.currentsong()["track"] == "1"
    assert client.status()["state"] == "play"


def test_stops_after_the_last_album(client, capsys):
    client.findadd("album", "Love Letters")
    client.play(0)

    dj.skip(client)

    assert client.status()["state"] == "stop"
    assert capsys.readouterr().out == "That was the last album.\n"


def test_refuses_when_nothing_plays(client):
    client.findadd("album", "Love Letters")

    with pytest.raises(SystemExit, match="nothing is playing"):
        dj.skip(client)

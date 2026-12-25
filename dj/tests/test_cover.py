"""dj cover: the cover of the album playing, for the Telegram player."""

import pytest
from conftest import EMBEDDED_COVER, FOLDER_COVER

from oldaq.music import dj


def test_the_cover_in_the_album_s_folder(client, capsysbinary):
    dj.queue(client, "Love Letters")
    capsysbinary.readouterr()

    dj.cover(client)

    assert capsysbinary.readouterr().out == FOLDER_COVER[1]


def test_the_cover_embedded_in_the_files(client, capsysbinary):
    dj.queue(client, "Night Thoughts")
    capsysbinary.readouterr()

    dj.cover(client)

    assert capsysbinary.readouterr().out == EMBEDDED_COVER[1]


def test_an_album_without_a_cover(client):
    dj.queue(client, "Summer 08")

    with pytest.raises(SystemExit, match="Metronomy - Summer 08 has no cover"):
        dj.cover(client)


def test_nothing_playing_has_no_cover(client):
    with pytest.raises(SystemExit, match="nothing is playing"):
        dj.cover(client)

"""dj volume: MPD's volume, for the Telegram player's buttons."""

import json
import subprocess
import sys

import pytest

from oldaq.music import dj


def test_shows_the_volume(client, capsys):
    dj.volume(client)

    assert capsys.readouterr().out == "Volume 100%\n"


def test_turns_it_down_and_up(client, capsys):
    dj.volume(client, "-5")
    dj.volume(client, "-5")
    dj.volume(client, "+5")

    assert capsys.readouterr().out == "Volume 95%\nVolume 90%\nVolume 95%\n"
    assert client.status()["volume"] == "95"


def test_sets_it(client, capsys):
    dj.volume(client, "30")

    assert client.status()["volume"] == "30"


def test_stays_between_0_and_100(client, capsys):
    dj.volume(client, "+5")
    dj.volume(client, "3")
    dj.volume(client, "-5")

    assert capsys.readouterr().out.splitlines() == ["Volume 100%", "Volume 3%", "Volume 0%"]


def test_refuses_what_is_not_a_number(client):
    with pytest.raises(SystemExit, match="not a volume"):
        dj.volume(client, "loud")


def test_without_a_mixer_the_amplifier_has_the_volume():
    class NoMixer:
        def status(self):
            return {"state": "stop", "volume": "-1"}

    with pytest.raises(SystemExit, match="no volume control"):
        dj.volume(NoMixer())
    assert dj.status(NoMixer())["volume"] is None


def test_status_follows_volume_changes(client, mpd_server, monkeypatch):
    monkeypatch.setenv("MPD_HOST", "127.0.0.1")
    monkeypatch.setenv("MPD_PORT", str(mpd_server))
    follow = subprocess.Popen([sys.executable, "-m", "oldaq.music.dj", "status", "--json", "--follow"],
                              stdout=subprocess.PIPE, text=True)
    try:
        first = json.loads(follow.stdout.readline())
        client.setvol(40)
        second = json.loads(follow.stdout.readline())
    finally:
        follow.terminate()

    assert (first["volume"], second["volume"]) == (100, 40)

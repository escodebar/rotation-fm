"""dj records what it was asked to do, who asked, and whether it worked."""

import pytest

from oldaq.music import dj
from oldaq.music.events import read


@pytest.fixture
def run(mpd_server, monkeypatch):
    monkeypatch.setenv("MPD_HOST", "127.0.0.1")
    monkeypatch.setenv("MPD_PORT", str(mpd_server))

    def run(*argv):
        try:
            return dj.main(list(argv))
        except SystemExit as stop:
            return stop.code

    return run


@pytest.fixture
def events(tmp_path):
    return lambda: read(tmp_path / "dj-state" / "events.sqlite")


def test_queuing_an_album(client, run, events):
    run("queue", "Love Letters")

    [event] = events()
    assert (event["kind"], event["result"], event["via"]) == ("queued", "done", "terminal")
    assert event["who"].startswith("user:")
    album = event["details"]["album"]
    assert (album["artist"], album["album"], event["details"]["when"]) == ("Metronomy", "Love Letters", "next")
    assert album["file"].startswith("Metronomy/Love Letters/")


def test_skipping_says_what_was_skipped_and_what_came_next(client, run, events):
    run("queue", "Love Letters")
    run("queue", "Summer 08")
    run("skip")

    event = events()[-1]
    assert (event["kind"], event["result"]) == ("skipped", "done")
    assert event["details"]["skipped"]["album"] == "Love Letters"
    assert event["details"]["next"]["album"] == "Summer 08"


def test_what_went_wrong_is_the_result(client, run, events, capsys):
    assert run("skip") == "dj: nothing is playing"
    run("queue", "No Such Album")

    assert [(e["kind"], e["result"]) for e in events()] == [
        ("skipped", "nothing is playing"), ("queued", "no album matches 'No Such Album'")]


def test_changing_the_volume_but_not_looking_at_it(client, run, events):
    run("volume")
    run("volume", "-5")

    [event] = events()
    assert event["kind"] == "set volume"
    assert event["details"] == {"change": "-5", "from": 100, "to": 95}


def test_only_showing_records_nothing(client, run, events, tmp_path, capsys):
    run("status")
    run("albums")

    assert not (tmp_path / "dj-state" / "events.sqlite").exists()


def test_the_bot_says_who_is_acting(client, run, events, monkeypatch):
    monkeypatch.setenv("DJ_WHO", "telegram:222")
    monkeypatch.setenv("DJ_WHO_NAME", "Ana (@ana)")
    monkeypatch.setenv("DJ_VIA", "telegram")

    run("queue", "Love Letters")

    [event] = events()
    assert (event["who"], event["who_name"], event["via"]) == ("telegram:222", "Ana (@ana)", "telegram")


def test_without_its_database_dj_does_the_same(client, run, monkeypatch, tmp_path, capsys):
    (tmp_path / "blocked").write_text("a file where the folder should be")
    monkeypatch.setenv("DJ_STATE", str(tmp_path / "blocked"))

    assert run("queue", "Love Letters") == 0

    out, err = capsys.readouterr()
    assert out == "Playing Metronomy - Love Letters\n"
    assert "dj: warning: could not record" in err
    assert client.currentsong()["album"] == "Love Letters"


def test_the_curator_is_told_who_asked_for_the_playlist():
    environ = {"PATH": "/bin", "DJ_WHO": "telegram:222", "DJ_WHO_NAME": "Ana (@ana)", "DJ_VIA": "telegram"}

    passed = dj.for_curator(environ)

    assert (passed["CURATOR_WHO"], passed["CURATOR_WHO_NAME"], passed["CURATOR_VIA"]) == (
        "telegram:222", "Ana (@ana)", "telegram")
    assert "CURATOR_WHO" not in dj.for_curator({"PATH": "/bin"})  # from the terminal: the curator's own user

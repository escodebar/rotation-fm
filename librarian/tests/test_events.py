"""The librarian records what happens to the library, one event per album."""

import json

import pytest
from conftest import break_file, make_track

from oldaq.music import librarian


@pytest.fixture
def events(broker):
    return lambda: broker.read("librarian")


@pytest.fixture
def incoming(beets, tmp_path, monkeypatch):
    folder = tmp_path / "incoming"
    folder.mkdir()
    monkeypatch.setenv("LIBRARIAN_INCOMING", str(folder))
    for name in ("LIBRARIAN_WHO", "LIBRARIAN_WHO_NAME", "LIBRARIAN_VIA", "LIBRARIAN_EVENTS"):
        monkeypatch.delenv(name, raising=False)

    def bring(artist, album, tracks=2):
        for n in range(1, tracks + 1):
            make_track(folder / artist / album / f"{n:02} Track {n}.flac", artist, album, n)
        return str(folder / artist / album)

    return bring


def import_(capsys):
    librarian.main(["import", "--json"])
    return json.loads(capsys.readouterr().out)


def kinds(events):
    return [(e["kind"], e["result"]) for e in events()]


def test_an_album_beets_cant_place_is_put_on_hold_then_imported_as_tagged(incoming, capsys, events):
    folder = incoming("Suede", "Night Thoughts")

    [held] = import_(capsys)["pending"]
    assert librarian.main(["resolve", held["id"], "--as-is"]) == 0

    on_hold, imported = events()
    assert on_hold["kind"] == "put on hold"
    assert on_hold["details"] == {"folder": folder, "tracks": 2, "tagged_as": "Suede - Night Thoughts",
                                  "suggestions": 0}
    assert (imported["kind"], imported["details"]["how"], imported["details"]["source"]) == (
        "imported", "as tagged", folder)
    album = imported["details"]["album"]
    assert (album["artist"], album["album"]) == ("Suede", "Night Thoughts")
    assert album["folder"].endswith("Night Thoughts")
    assert imported["who"].startswith("user:") and imported["via"] == "terminal"


def test_skipping_a_held_album_leaves_it_out(incoming, capsys, events):
    folder = incoming("Suede", "Night Thoughts")
    [held] = import_(capsys)["pending"]

    librarian.main(["resolve", held["id"], "--skip"])

    assert events()[-1]["kind"] == "left out" and events()[-1]["details"] == {"folder": folder}


def test_an_incoming_folder_that_isnt_there(beets, monkeypatch, tmp_path, capsys, events):
    monkeypatch.setenv("LIBRARIAN_INCOMING", str(tmp_path / "nowhere"))

    librarian.main(["import"])

    [event] = events()
    assert (event["kind"], event["result"]) == ("import failed", f"{tmp_path / 'nowhere'} does not exist")


def test_checking_a_sound_album(beets, capsys, events):
    _, add_album = beets
    add_album("Metronomy", "Love Letters")

    librarian.main(["check", "Love Letters"])

    [event] = events()
    assert (event["kind"], event["details"]["found"]) == ("checked", "sound")
    assert event["details"]["album"]["album"] == "Love Letters"


def test_checking_a_broken_album_removes_it(beets, capsys, events):
    _, add_album = beets
    folder = add_album("Metronomy", "Love Letters")
    break_file(folder / "02 Track 2.flac")

    librarian.main(["check", "Love Letters"])

    checked, removed = events()
    assert checked["details"]["found"] == ["02 Track 2.flac: doesn't play to the end"]
    assert (removed["kind"], removed["details"]["when"]) == ("removed", "on request")
    assert removed["details"]["problems"] == ["02 Track 2.flac: doesn't play to the end"]


def test_the_bot_says_who_is_acting(incoming, capsys, events, monkeypatch):
    monkeypatch.setenv("LIBRARIAN_WHO", "telegram:111")
    monkeypatch.setenv("LIBRARIAN_VIA", "telegram")
    incoming("Suede", "Night Thoughts")

    import_(capsys)

    [event] = events()
    assert (event["who"], event["via"]) == ("telegram:111", "telegram")


def test_without_nats_the_librarian_does_the_same(incoming, capsys, monkeypatch, tmp_path, events):
    monkeypatch.setenv("ROTATION_FM_MQTT", "mqtt://127.0.0.1:9")
    incoming("Suede", "Night Thoughts")

    assert len(import_(capsys)["pending"]) == 1
    assert events() == []
    assert (tmp_path / "state" / "unsent.jsonl").exists()  # sent next time


def test_switched_off_the_librarian_records_nothing(incoming, capsys, monkeypatch, events):
    monkeypatch.setenv("LIBRARIAN_EVENTS", "off")
    incoming("Suede", "Night Thoughts")

    assert len(import_(capsys)["pending"]) == 1
    assert events() == []

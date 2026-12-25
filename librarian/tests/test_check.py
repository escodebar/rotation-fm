"""librarian check: an album with a track that doesn't play to the end, or a
track missing, is removed from the library and its files deleted."""

import json
import subprocess

import pytest
from conftest import albums, break_file, damage_file, make_track

from oldaq.music import librarian


def check(capsys, *args):
    assert librarian.main(["check", "--json", *args]) == 0
    return json.loads(capsys.readouterr().out)


def test_sound_albums_stay(beets, capsys):
    _, add_album = beets
    add_album("Metronomy", "Love Letters", total=2)
    add_album("Suede", "Night Thoughts")

    assert check(capsys) == {"checked": 2, "removed": []}
    assert albums() == ["Metronomy - Love Letters", "Suede - Night Thoughts"]


def test_a_file_cut_short_removes_the_album_and_deletes_it(beets, capsys):
    _, add_album = beets
    folder = add_album("Metronomy", "Love Letters")
    add_album("Suede", "Night Thoughts")
    break_file(folder / "02 Track 2.flac")

    report = check(capsys)

    assert [entry["album"] for entry in report["removed"]] == ["Metronomy - Love Letters"]
    (problem,) = report["removed"][0]["problems"]
    assert problem == "02 Track 2.flac: doesn't play to the end"
    assert albums() == ["Suede - Night Thoughts"]
    assert not list(folder.glob("*.flac"))  # deleted, the good track too


def test_a_damaged_file_removes_the_album(beets, capsys):
    _, add_album = beets
    folder = add_album("Metronomy", "Love Letters")
    damage_file(folder / "01 Track 1.flac")

    report = check(capsys)

    assert report["removed"][0]["problems"][0].startswith("01 Track 1.flac: doesn't play to the end")
    assert albums() == []


def test_a_missing_file_removes_the_album(beets, capsys):
    _, add_album = beets
    folder = add_album("Metronomy", "Love Letters")
    (folder / "01 Track 1.flac").unlink()

    report = check(capsys)

    assert report["removed"][0]["problems"] == ["01 Track 1.flac: the file is missing"]
    assert albums() == []


def test_fewer_tracks_than_the_tags_say_removes_the_album(beets, capsys):
    _, add_album = beets
    add_album("Metronomy", "Love Letters", tracks=2, total=3)

    report = check(capsys)

    assert report["removed"][0]["problems"] == ["1 of 3 tracks missing"]


def test_without_a_track_total_an_album_is_not_judged_incomplete(beets, capsys):
    _, add_album = beets
    add_album("Metronomy", "Love Letters", tracks=2)

    assert check(capsys)["removed"] == []


def test_other_formats_are_checked_with_ffmpeg(beets, capsys, tmp_path):
    music, _ = beets
    folder = music / "Suede" / "Night Thoughts"
    for n in (1, 2):
        make_track(tmp_path / f"{n}.flac", "Suede", "Night Thoughts", n)
        folder.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(tmp_path / f"{n}.flac"),
                        "-c:a", "libvorbis", str(folder / f"{n:02} Track {n}.ogg")], check=True)
    subprocess.run(["beet", "import", "-q", "-A", "-C", str(folder)], check=True, capture_output=True)
    assert check(capsys)["removed"] == []

    damage_file(folder / "02 Track 2.ogg")

    assert check(capsys)["removed"][0]["problems"][0].startswith("02 Track 2.ogg: doesn't play to the end")


def test_one_album_by_its_title(beets, capsys):
    _, add_album = beets
    add_album("Metronomy", "Love Letters", tracks=2, total=3)  # incomplete, but not checked
    add_album("Suede", "Night Thoughts")

    assert check(capsys, "night") == {"checked": 1, "removed": []}
    assert len(albums()) == 2


def test_an_ambiguous_title_is_refused(beets, capsys):
    _, add_album = beets
    add_album("Suede", "Night Thoughts")
    add_album("Bob Seger", "Night Moves")

    assert librarian.main(["check", "Night"]) == 1
    assert "matches several albums" in capsys.readouterr().err
    assert librarian.main(["check", "Night", "--artist", "Suede"]) == 0


def test_an_album_imported_with_a_broken_track_is_removed_right_away(beets, tmp_path, monkeypatch, capsys):
    """resolve --as-is imports, then checks what it imported."""
    incoming = tmp_path / "incoming"
    folder = incoming / "Suede" / "Night Thoughts"
    for n in (1, 2):
        make_track(folder / f"{n:02} Track {n}.flac", "Suede", "Night Thoughts", n)
    break_file(folder / "02 Track 2.flac")
    monkeypatch.setenv("LIBRARIAN_INCOMING", str(incoming))
    assert librarian.main(["import", "--json"]) == 0  # no metadata source: it waits for a decision
    (entry,) = json.loads(capsys.readouterr().out)["pending"]

    assert librarian.main(["resolve", entry["id"], "--as-is"]) == 1

    message = capsys.readouterr().out
    assert message.startswith("Removed Suede - Night Thoughts: 02 Track 2.flac: doesn't play to the end")
    assert albums() == []
    assert (folder / "01 Track 1.flac").exists()  # the incoming copy is left alone

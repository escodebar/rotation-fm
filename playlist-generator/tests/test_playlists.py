"""Selecting albums for a playlist, and writing it."""

from datetime import datetime, timedelta, timezone

import pytest

from oldaq.music import playlist_generator as generator
from oldaq.music.playlist_generator import MONTH, PLAYLISTS, Album, find, most_played, write_m3u

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)


def album(name, *days_ago):
    """An album played completely on each of the given days."""
    return Album(hash(name), name, [], [f"/m/{name}/1.flac", f"/m/{name}/2.flac"],
                 plays=[NOW - timedelta(days=d) for d in days_ago])


def names(albums):
    return [a.name for a in albums]


def test_most_played_comes_first():
    albums = [album("Once", 1), album("Thrice", 1, 2, 3), album("Twice", 1, 2)]

    assert names(most_played(10)(albums, NOW)) == ["Thrice", "Twice", "Once"]


def test_albums_never_played_are_left_out():
    albums = [album("Never"), album("Once", 1)]

    assert names(most_played(10)(albums, NOW)) == ["Once"]


def test_a_playlist_holds_at_most_its_number_of_albums():
    albums = [album(f"Album {n}", *range(n)) for n in range(1, 8)]

    assert names(most_played(5)(albums, NOW)) == ["Album 7", "Album 6", "Album 5", "Album 4", "Album 3"]


def test_only_plays_within_the_period_count():
    albums = [
        album("Old favourite", 40, 50, 60, 70),  # played a lot, but not this month
        album("Recent", 1, 2),
        album("Once this month", 45, 50, 5),
    ]

    assert names(most_played(5, MONTH)(albums, NOW)) == ["Recent", "Once this month"]


def test_equally_played_albums_go_by_most_recent_play():
    albums = [album("Earlier", 10, 20), album("Later", 3, 30)]

    assert names(most_played(10)(albums, NOW)) == ["Later", "Earlier"]


@pytest.mark.parametrize("name", ["top-10", "Top 10", "TOP10", "top_10"])
def test_playlist_names_ignore_case_spaces_and_hyphens(name):
    assert find(name) == "Top 10"


def test_unknown_playlist_names_are_refused():
    with pytest.raises(KeyError):
        find("to discover")


def test_the_playlists_are_the_documented_ones():
    assert list(PLAYLISTS) == ["Flavor of the Month", "Flavor of the Season", "Flavor of the Year",
                               "Top 10", "Top 50", "Top 250"]


def test_writes_an_m3u_with_absolute_paths_in_album_order(tmp_path):
    path = write_m3u(tmp_path / "playlists", "Top 10", [album("B"), album("A")])

    assert path == tmp_path / "playlists" / "Top 10.m3u"
    assert path.read_text().splitlines() == [
        "#EXTM3U", "/m/B/1.flac", "/m/B/2.flac", "/m/A/1.flac", "/m/A/2.flac",
    ]


def test_writing_again_replaces_the_playlist(tmp_path):
    write_m3u(tmp_path, "Top 10", [album("Old")])
    write_m3u(tmp_path, "Top 10", [album("New")])

    assert (tmp_path / "Top 10.m3u").read_text().splitlines()[1:] == ["/m/New/1.flac", "/m/New/2.flac"]
    assert [p.name for p in tmp_path.iterdir()] == ["Top 10.m3u"]


def test_list_prints_the_names_without_generating(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("PLAYLISTS_DIR", str(tmp_path))
    monkeypatch.setenv("LISTENING_HISTORY_URL", "http://127.0.0.1:9")  # never asked

    assert generator.main(["--list"]) == 0

    assert capsys.readouterr().out.splitlines() == list(generator.PLAYLISTS)
    assert list(tmp_path.iterdir()) == []

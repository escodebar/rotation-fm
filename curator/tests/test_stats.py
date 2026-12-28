"""curator stats: the albums with their plays and skips, in three orders."""

import json
from datetime import timedelta

import pytest

from oldaq.music import curator
from oldaq.music.curator import Album, stats

from test_playlists import NOW, album, names, skipped


def test_most_played_first_ties_most_recently_played_first():
    albums = [album("Once", 1), album("Thrice", 9, 8, 7), album("Twice long ago", 30, 31),
              album("Twice lately", 2, 3), album("Never")]

    assert names(stats(albums, "plays")) == ["Thrice", "Twice lately", "Twice long ago", "Once"]


def test_least_played_only_counts_albums_played_at_least_once():
    albums = [album("Never"), album("Thrice", 1, 2, 3), album("Once lately", 1), album("Once long ago", 50)]

    assert names(stats(albums, "least")) == ["Once long ago", "Once lately", "Thrice"]


def test_most_skipped_includes_albums_also_played_a_lot():
    albums = [skipped(album("Loved, skipped once", 1, 2, 3, 4), 5), skipped(album("Skipped twice"), 3, 4),
              skipped(album("Skipped once long ago"), 40), album("Never skipped", 1)]

    assert names(stats(albums, "skips")) == ["Skipped twice", "Loved, skipped once", "Skipped once long ago"]


def library(monkeypatch, albums):
    """The curator's library and history, as given."""
    monkeypatch.setattr(curator, "read_library", lambda: ({a.id: a for a in albums}, {}))
    monkeypatch.setattr(curator, "read_events", lambda: [])
    monkeypatch.setattr(curator, "now", lambda: NOW)


def named(artist, title, *days_ago):
    a = album(f"{artist} - {title}", *days_ago)
    a.artist, a.album = artist, title
    return a


def test_stats_prints_the_numbers(monkeypatch, capsys):
    library(monkeypatch, [skipped(named("Metronomy", "Love Letters", 3, 4), 1), named("Suede", "Night Thoughts", 10)])

    assert curator.main(["stats"]) == 0

    assert capsys.readouterr().out.splitlines() == [
        " 2▶  1⏭  Metronomy - Love Letters  last played 2026-12-21",
        " 1▶      Suede - Night Thoughts  last played 2026-12-14",
    ]


def test_stats_as_json(monkeypatch, capsys):
    love_letters = skipped(named("Metronomy", "Love Letters", 3, 4), 1)
    love_letters.musicbrainz_albumid = "c1a2"
    library(monkeypatch, [love_letters])

    assert curator.main(["stats", "--json", "--by", "skips"]) == 0

    [line] = capsys.readouterr().out.splitlines()
    assert json.loads(line) == {
        "artist": "Metronomy", "album": "Love Letters", "musicbrainz_albumid": "c1a2", "plays": 2, "skips": 1,
        "first_played": (NOW - timedelta(days=4)).isoformat(), "last_played": (NOW - timedelta(days=3)).isoformat(),
        "last_skipped": (NOW - timedelta(days=1)).isoformat(),
    }


def test_stats_limit(monkeypatch, capsys):
    library(monkeypatch, [named("A", "One", 1), named("B", "Two", 1, 2), named("C", "Three", 1, 2, 3)])

    assert curator.main(["stats", "--limit", "2", "--json"]) == 0

    assert [json.loads(line)["album"] for line in capsys.readouterr().out.splitlines()] == ["Three", "Two"]


def test_stats_records_nothing_and_writes_no_playlist(monkeypatch, capsys, tmp_path, broker):
    monkeypatch.setenv("PLAYLISTS_DIR", str(tmp_path / "playlists"))
    library(monkeypatch, [named("A", "One", 1)])

    curator.main(["stats"])

    assert not (tmp_path / "playlists").exists()
    assert broker.read("curator") == []


def test_stats_without_nats_says_so(monkeypatch, tmp_path):
    monkeypatch.setattr(curator, "read_library", lambda: ({}, {}))
    monkeypatch.setenv("ROTATION_FM_NATS", "nats://127.0.0.1:9")

    with pytest.raises(SystemExit, match="curator: can't read what was played"):
        curator.main(["stats"])


def test_stats_order_must_be_known(capsys):
    with pytest.raises(SystemExit):
        curator.main(["stats", "--by", "loudest"])
    assert "invalid choice" in capsys.readouterr().err

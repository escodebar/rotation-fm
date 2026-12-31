"""Selecting albums for a playlist, and writing it."""

from datetime import datetime, timedelta, timezone

import pytest

from rotation_fm import curator
from rotation_fm.curator import MONTH, PLAYLISTS, Album, find, most_played, write_m3u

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


def documented_playlists():
    """The playlist names under "Generated Playlists" in the README."""
    from pathlib import Path
    readme = (Path(__file__).parents[1] / "README.md").read_text()
    section = readme.split("## Generated Playlists")[1].split("\n## ")[0]
    lines = section.splitlines()
    return [line for line, after in zip(lines, lines[1:] + [""]) if line and after.startswith(": ")]


def test_the_playlists_are_the_documented_ones():
    assert list(PLAYLISTS) == documented_playlists()
    assert "Unplayed" in PLAYLISTS and "Top 10" in PLAYLISTS  # the README was read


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
    monkeypatch.setenv("ROTATION_FM_NATS", "nats://127.0.0.1:9")  # never asked

    assert curator.main(["--list"]) == 0

    assert capsys.readouterr().out.splitlines() == list(curator.PLAYLISTS)
    assert list(tmp_path.iterdir()) == []


# --- Unplayed, Discarded, Forgotten, Keepers ---------------------------------


def skipped(a, *days_ago):
    a.skips = [NOW - timedelta(days=d) for d in days_ago]
    return a


def heard(a):
    a.heard = True
    return a


def test_unplayed_lists_albums_not_a_track_was_heard_of_by_artist_and_title():
    albums = [album("Suede - Night Thoughts"), heard(album("Metronomy - Summer 08")),
              album("metronomy - Love Letters"), heard(album("Blur - Parklife", 3))]

    assert names(PLAYLISTS["Unplayed"](albums, NOW)) == ["metronomy - Love Letters", "Suede - Night Thoughts"]


def test_discarded_lists_albums_skipped_twice_and_never_played_most_skipped_first():
    albums = [skipped(album("Once"), 1), skipped(album("Twice"), 1, 2), skipped(album("Thrice"), 1, 2, 3),
              skipped(album("Played too", 5), 1, 2, 3)]

    assert names(PLAYLISTS["Discarded"](albums, NOW)) == ["Thrice", "Twice"]


def test_forgotten_lists_albums_played_3_times_but_not_in_the_past_year():
    albums = [album("Old favourite", 400, 500, 600, 700), album("Still played", 10, 400, 500),
              album("Twice, long ago", 400, 500), album("Old", 370, 380, 390)]

    assert names(PLAYLISTS["Forgotten"](albums, NOW)) == ["Old favourite", "Old"]


def test_a_few_weeks_of_playing_an_album_a_lot_doesnt_make_it_a_keeper():
    # NOW is in December 2026: 10, 20, ... days ago are this quarter.
    albums = [album("Fad", 1, 3, 5, 7, 9, 11, 13, 15, 17, 19),
              album("Lasting", 10, 100, 200),  # Oct-Dec, Jul-Sep, Apr-Jun 2026
              album("Lasting longer", 10, 100, 200, 300, 400)]

    assert names(PLAYLISTS["Keepers"](albums, NOW)) == ["Lasting longer", "Lasting"]


def test_each_year_has_its_own_quarters():
    a_year = 365
    albums = [album("Every December", 10, 10 + a_year, 10 + 2 * a_year)]

    assert names(PLAYLISTS["Keepers"](albums, NOW)) == ["Every December"]


def test_second_chance_lists_albums_played_once_more_than_a_month_ago():
    albums = [album("Once, long ago", 200), album("Once, lately", 5), album("Twice", 100, 200),
              album("Once, a while ago", 60), album("Never")]

    assert names(PLAYLISTS["Second Chance"](albums, NOW)) == ["Once, long ago", "Once, a while ago"]


# --- What it records ------------------------------------------------------------


def test_each_playlist_made_is_recorded_with_its_albums_ranked(tmp_path, monkeypatch, capsys, broker):
    love_letters = Album(1, "Metronomy - Love Letters", [11], ["/m/LL/1.flac"], artist="Metronomy",
                         album="Love Letters", musicbrainz_albumid="mbid-ll")
    summer = Album(2, "Metronomy - Summer 08", [21], ["/m/S8/1.flac"], artist="Metronomy", album="Summer 08")

    def count(albums, lookup, events):
        love_letters.plays = [NOW - timedelta(days=d) for d in (1, 2)]
        summer.plays = [NOW - timedelta(days=1)]

    monkeypatch.setattr(curator, "read_library", lambda: ({1: love_letters, 2: summer}, {}))
    monkeypatch.setattr(curator, "read_events", lambda: [])
    monkeypatch.setattr(curator, "count_plays_and_skips", count)
    monkeypatch.setenv("PLAYLISTS_DIR", str(tmp_path / "playlists"))
    monkeypatch.setenv("CURATOR_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("CURATOR_WHO", "telegram:111")
    monkeypatch.setenv("CURATOR_VIA", "telegram")

    assert curator.main(["Top 10"]) == 0

    [event] = broker.read("curator")
    assert (event["kind"], event["who"], event["via"]) == ("generated", "telegram:111", "telegram")
    assert event["details"] == {"playlist": "Top 10", "shuffled": False, "albums": [
        {"rank": 1, "artist": "Metronomy", "album": "Love Letters", "musicbrainz_albumid": "mbid-ll"},
        {"rank": 2, "artist": "Metronomy", "album": "Summer 08", "musicbrainz_albumid": None}]}


def test_listing_the_names_records_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CURATOR_STATE", str(tmp_path / "state"))

    curator.main(["--list"])

    assert not (tmp_path / "state").exists()


# --- Reading what was played -----------------------------------------------------


def test_plays_and_skips_come_from_the_trackers_events(tmp_path, monkeypatch, broker):
    from rotation_fm.events import Events

    tracker = Events("mpd-tracker", environ={**broker.environ, "MPD_TRACKER_STATE": str(tmp_path)})
    for minutes, kind in ((0, "started"), (3, "finished"), (4, "changed volume")):
        details = {} if kind == "changed volume" else {"file": "LL/1.flac", "musicbrainz_trackid": None,
                                                "listened": 180.0 if kind == "finished" else 0.0, "duration": 180.0}
        tracker.record(kind, actor=("mpd", None, "mpd"), at=NOW + timedelta(minutes=minutes), **details)
    Events("dj", environ={**broker.environ, "DJ_STATE": str(tmp_path)}).record("played", playlist="Top 10")

    start, finish = curator.read_events()

    assert (start["type"], start["file"], start["time"]) == ("started", "LL/1.flac", NOW)
    assert (finish["type"], finish["listened"]) == ("finished", 180.0)


def test_without_nats_it_stops_instead_of_counting_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(curator, "read_library", lambda: ({}, {}))
    monkeypatch.setenv("ROTATION_FM_NATS", "nats://127.0.0.1:9")
    monkeypatch.setenv("PLAYLISTS_DIR", str(tmp_path / "playlists"))

    with pytest.raises(SystemExit, match="curator: can't read what was played"):
        curator.main(["Top 10"])

    assert not (tmp_path / "playlists").exists()

import pytest

from smart_playlists import rules
from smart_playlists.library import Album
from smart_playlists.rules import Entry

from .helpers import NOW, at


def entry(name, added=at(days=-400), plays=(), skips=()):
    return Entry(Album(name, [f"{name}/1"], added), list(plays), list(skips))


def names(entries):
    return [e.album.key for e in entries]


def select(playlist, *entries):
    return names(rules.PLAYLISTS[playlist](list(entries), NOW))


def test_to_discover_has_unplayed_albums_added_in_the_past_month():
    assert select(
        "To Discover",
        entry("new", added=at(days=-3)),
        entry("newer", added=at(days=-1)),
        entry("new but played", added=at(days=-3), plays=[at(days=-2)]),
        entry("old", added=at(days=-40)),
    ) == ["newer", "new"]


def test_to_refurbish_has_recent_albums_skipped_one_to_three_times():
    assert select(
        "To Refurbish",
        entry("once", added=at(days=-60), skips=[at(days=-50)]),
        entry("three", added=at(days=-10), skips=[at(days=-9)] * 3),
        entry("four", added=at(days=-10), skips=[at(days=-9)] * 4),
        entry("never", added=at(days=-10)),
        entry("too old", added=at(days=-100), skips=[at(days=-50)]),
    ) == ["three", "once"]


def test_to_delete_has_albums_skipped_more_than_three_times_in_the_past_month():
    assert select(
        "To Delete",
        entry("four", skips=[at(days=-1)] * 4),
        entry("six", skips=[at(days=-1)] * 6),
        entry("three", skips=[at(days=-1)] * 3),
        entry("long ago", skips=[at(days=-40)] * 4),
    ) == ["six", "four"]


@pytest.mark.parametrize(
    "playlist, days", [("Flavor of the Month", 30), ("Flavor of the Season", 90), ("Flavor of the Year", 365)]
)
def test_flavor_playlists_order_albums_by_plays_in_their_period(playlist, days):
    inside, outside = at(days=-(days - 1)), at(days=-(days + 1))
    assert select(
        playlist,
        entry("once", plays=[inside]),
        entry("twice", plays=[inside, inside]),
        entry("before", plays=[outside] * 5),
        entry("never"),
    ) == ["twice", "once"]


def test_ties_go_to_the_most_recently_played():
    assert select(
        "Top 10",
        entry("earlier", plays=[at(days=-5)]),
        entry("later", plays=[at(days=-1)]),
    ) == ["later", "earlier"]


@pytest.mark.parametrize("playlist, size", [("Top 10", 10), ("Top 50", 50), ("Top 250", 250)])
def test_top_playlists_hold_the_most_played_albums(playlist, size):
    entries = [entry(f"album {n}", plays=[at(days=-1000)] * n) for n in range(1, 301)]
    result = select(playlist, *entries)
    assert len(result) == size
    assert result[0] == "album 300"


def test_playlists_can_be_named_loosely():
    assert rules.find("to-discover") == "To Discover"
    assert rules.find("flavor of the month") == "Flavor of the Month"
    assert rules.find("top-10") == "Top 10"
    with pytest.raises(KeyError):
        rules.find("nope")

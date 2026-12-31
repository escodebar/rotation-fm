"""Plays and skips, as defined in the README.

- An album counts as played if it was listened to from start to end.
- An album counts as skipped if, while playing it, a different album was chosen.
- Stopping playback is not a skip; neither is starting the same album over.
"""

from datetime import datetime, timedelta, timezone

import pytest

from rotation_fm.curator import Album, count_plays_and_skips


@pytest.fixture
def albums():
    return {
        1: Album(1, "Metronomy - Love Letters", [11, 12, 13], ["/m/LL/1.flac", "/m/LL/2.flac", "/m/LL/3.flac"]),
        2: Album(2, "Metronomy - Summer 08", [21, 22], ["/m/S8/1.flac", "/m/S8/2.flac"]),
    }


@pytest.fixture
def lookup():
    """Paths as MPD reports them (relative to the music folder) -> (album, track)."""
    return {
        "LL/1.flac": (1, 11), "LL/2.flac": (1, 12), "LL/3.flac": (1, 13),
        "S8/1.flac": (2, 21), "S8/2.flac": (2, 22),
        "mbid-ll-3": (1, 13),
    }


class History:
    """Writes events the way the MPD tracker records them."""

    def __init__(self):
        self.events = []
        self.time = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)

    def event(self, kind, file, mbid=""):
        self.time += timedelta(minutes=1)
        self.events.append({"type": kind, "file": file, "time": self.time, "musicbrainz_trackid": mbid})
        return self.time

    def listen(self, *files):
        """Listen to each track completely; returns when the last one finished."""
        for file in files:
            self.event("started", file)
            finished = self.event("finished", file)
        return finished

    def abandon(self, file):
        """Start a track and leave it (stop, or jump elsewhere)."""
        self.event("started", file)
        return self.event("interrupted", file)


def count(albums, lookup, history):
    count_plays_and_skips(albums, lookup, history.events)
    return {album.id: (len(album.plays), len(album.skips)) for album in albums.values()}


def test_an_album_listened_to_from_start_to_end_is_played(albums, lookup):
    history = History()
    finished = history.listen("LL/1.flac", "LL/2.flac", "LL/3.flac")

    assert count(albums, lookup, history)[1] == (1, 0)
    assert albums[1].plays == [finished]


def test_each_listen_from_start_to_end_counts(albums, lookup):
    history = History()
    history.listen("LL/1.flac", "LL/2.flac", "LL/3.flac")
    history.listen("LL/1.flac", "LL/2.flac", "LL/3.flac")

    assert count(albums, lookup, history)[1] == (2, 0)


def test_a_track_jumped_over_means_not_played(albums, lookup):
    history = History()
    history.listen("LL/1.flac")
    history.abandon("LL/2.flac")
    history.listen("LL/3.flac")

    assert count(albums, lookup, history)[1] == (0, 0)


def test_stopping_is_neither_a_play_nor_a_skip(albums, lookup):
    history = History()
    history.listen("LL/1.flac")
    history.abandon("LL/2.flac")

    assert count(albums, lookup, history)[1] == (0, 0)


def test_choosing_another_album_while_playing_is_a_skip(albums, lookup):
    history = History()
    history.listen("LL/1.flac")
    history.abandon("LL/2.flac")
    history.listen("S8/1.flac", "S8/2.flac")

    assert count(albums, lookup, history) == {1: (0, 1), 2: (1, 0)}
    assert albums[1].skips == [history.events[4]["time"]]  # when Summer 08 started


def test_choosing_another_album_between_two_tracks_is_a_skip(albums, lookup):
    history = History()
    history.listen("LL/1.flac")
    history.listen("S8/1.flac", "S8/2.flac")

    assert count(albums, lookup, history)[1] == (0, 1)


def test_the_next_album_after_a_full_play_is_not_a_skip(albums, lookup):
    history = History()
    history.listen("LL/1.flac", "LL/2.flac", "LL/3.flac")
    history.listen("S8/1.flac", "S8/2.flac")

    assert count(albums, lookup, history) == {1: (1, 0), 2: (1, 0)}


def test_a_track_ends_before_the_next_starts_at_the_same_moment(albums, lookup):
    # The tracker records both in one update, with one time. The stream may
    # hold them the other way round (renaming published started before
    # finished): the album was still played to its end, not skipped.
    history = History()
    history.listen("LL/1.flac", "LL/2.flac")
    history.event("started", "LL/3.flac")
    moment = history.event("finished", "LL/3.flac")
    history.events.insert(-1, {"type": "started", "file": "S8/1.flac", "time": moment, "musicbrainz_trackid": ""})
    history.time = moment
    history.event("finished", "S8/1.flac")

    assert count(albums, lookup, history) == {1: (1, 0), 2: (0, 0)}


def test_starting_the_same_album_over_is_not_a_skip(albums, lookup):
    history = History()
    history.listen("LL/1.flac")
    history.abandon("LL/2.flac")
    history.listen("LL/1.flac", "LL/2.flac", "LL/3.flac")

    assert count(albums, lookup, history)[1] == (1, 0)


def test_tracks_are_recognized_by_musicbrainz_id_when_their_file_moved(albums, lookup):
    history = History()
    history.listen("LL/1.flac", "LL/2.flac")
    history.event("started", "Moved/03.flac", mbid="mbid-ll-3")
    history.event("finished", "Moved/03.flac", mbid="mbid-ll-3")

    assert count(albums, lookup, history)[1] == (1, 0)


def test_music_outside_the_library_is_ignored(albums, lookup):
    history = History()
    history.listen("Elsewhere/song.flac")
    history.listen("S8/1.flac", "S8/2.flac")

    assert count(albums, lookup, history) == {1: (0, 0), 2: (1, 0)}


def test_a_track_played_to_its_end_means_the_album_was_heard(albums, lookup):
    history = History()
    history.listen("S8/2.flac")  # one track, out of order: not a play

    count(albums, lookup, history)

    assert albums[2].heard and not albums[2].plays
    assert not albums[1].heard


def test_a_track_started_and_left_is_not_heard(albums, lookup):
    history = History()
    history.abandon("LL/1.flac")

    count(albums, lookup, history)

    assert not albums[1].heard

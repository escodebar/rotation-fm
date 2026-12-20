from datetime import datetime, timezone

from smart_playlists import database, library
from smart_playlists.albums import album_key
from smart_playlists.database import Event

from .helpers import NOW


def test_albums_are_grouped_and_ordered_by_disc_and_track():
    songs = [
        {"file": "x/d2t1", "album": "X", "albumartist": "Y", "disc": "2", "track": "1",
         "last-modified": "2026-01-02T00:00:00Z"},
        {"file": "x/d1t2", "album": "X", "albumartist": "Y", "disc": "1", "track": "2/2",
         "last-modified": "2026-01-01T00:00:00Z"},
        {"file": "x/d1t1", "album": "X", "albumartist": "Y", "disc": "1", "track": "1/2",
         "last-modified": "2026-01-03T00:00:00Z"},
        {"directory": "x"},
        {"file": "loose.flac"},
    ]
    albums = library.albums(songs)
    assert list(albums) == ["Y / X"]
    assert albums["Y / X"].files == ["x/d1t1", "x/d1t2", "x/d2t1"]
    assert albums["Y / X"].added == datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_added_date_prefers_mpds_added_field():
    songs = [{"file": "f", "album": "X", "albumartist": "Y", "added": "2025-05-05T00:00:00Z",
              "last-modified": "2026-01-01T00:00:00Z"}]
    assert library.albums(songs)["Y / X"].added.year == 2025


def test_album_identity():
    assert album_key({"album": "X", "albumartist": "Y", "artist": "Z"}) == "Y / X"
    assert album_key({"album": "X", "artist": ["Z", "W"]}) == "Z / X"
    assert album_key({"album": "X", "musicbrainz_albumid": "123"}) == "mbid:123"
    assert album_key({"title": "single"}) is None


def test_events_round_trip(tmp_path):
    connection = database.connect(tmp_path / "sub" / "events.db")
    event = Event(NOW, "finish", "a/1.flac", "Y / X", "1", 200.0)
    database.record(connection, event)
    assert list(database.events(connection)) == [event]

from . import factories
from beets.library import Library
from datetime import datetime
from datetime import timedelta
from datetime import timezone
import pytest


@pytest.fixture
def library(tmp_path):
    db_path = tmp_path / "library.db"
    return Library(str(db_path))


@pytest.fixture
def recent_album(library):
    yesterday = datetime.now(timezone.utc) - timedelta(days=1)
    tracks = factories.create_album(
        added=yesterday.timestamp(),
        album="Test Album",
        albumartist="Test Artist",
        num_tracks=12,
    )
    album = library.add_album(tracks)
    return album


@pytest.fixture
def old_album(library):
    last_year = datetime.now(timezone.utc) - timedelta(days=365)
    tracks = factories.create_album(
        added=last_year.timestamp(),
        album="Old Test Album",
        albumartist="Old Test Artist",
        num_tracks=10,
    )
    album = library.add_album(tracks)
    return album


@pytest.mark.factory_test
def test_recent_album_is_in_library(library, recent_album):
    assert recent_album.id is not None
    assert any(album.id == recent_album.id for album in library.albums())


@pytest.mark.factory_test
def test_old_album_is_in_library(library, old_album):
    assert old_album.id is not None
    assert any(album.id == old_album.id for album in library.albums())

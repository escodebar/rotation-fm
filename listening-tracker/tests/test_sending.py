"""What the tracker sees is published as events, with when it happened."""

from datetime import datetime, timedelta, timezone

import pytest

from oldaq.music.events import Events
from oldaq.music.events.testing import Broker
from oldaq.music.listening_tracker import Tracker, publish

ZURICH = timezone(timedelta(hours=1))


@pytest.fixture(scope="module")
def broker(tmp_path_factory):
    with Broker(tmp_path_factory.mktemp("nats")) as broker:
        broker.setup()
        yield broker


def test_what_the_tracker_sees_is_published_as_mpds_doing(tmp_path, broker):
    events = Events("listening-tracker", environ={**broker.environ, "LISTENING_TRACKER_STATE": str(tmp_path)})
    tracker = Tracker()
    song = {"id": "1", "file": "Metronomy/Love Letters/01.flac", "duration": "180.000",
            "musicbrainz_trackid": "mbid-1"}

    publish(events, tracker.update(datetime(2026, 12, 25, 22, 30, tzinfo=ZURICH), "play", song, 0.0))
    publish(events, tracker.update(datetime(2026, 12, 25, 22, 30, 40, tzinfo=ZURICH), "stop", None))

    start, interrupt = broker.read("listening-tracker")
    assert (start["kind"], start["time"], start["utc_offset"]) == ("start", "2026-12-25T21:30:00.000Z", 60)
    assert (start["who"], start["via"]) == ("mpd", "mpd")
    assert start["details"] == {"file": "Metronomy/Love Letters/01.flac", "musicbrainz_trackid": "mbid-1",
                                "listened": 0.0, "duration": 180.0}
    assert (interrupt["kind"], interrupt["details"]["reason"], interrupt["details"]["listened"]) == (
        "interrupt", "stopped", 40.0)

"""The listening history's HTTP API, as documented in its README."""

import json
import socket
import threading
from datetime import datetime
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from oldaq.music.listening_history import Store, handler


@pytest.fixture
def database(tmp_path):
    return tmp_path / "history.db"


@pytest.fixture
def url(database):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler(Store(database)))
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def post(url, body, path="/events"):
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    request = Request(url + path, data=data, headers={"Content-Type": "application/json"})
    try:
        with urlopen(request) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, json.load(error)


def get(url, query=""):
    with urlopen(url + "/events" + query) as response:
        return json.load(response)


def files(events):
    return [e["file"] for e in events]


def test_stores_an_event_and_returns_it_with_an_id(url):
    status, stored = post(url, {"type": "start", "file": "A/1.flac", "time": "2026-12-24T20:00:00+00:00",
                                "musicbrainz_trackid": "mbid", "listened": 0, "duration": 180.0})

    assert status == 201
    assert stored["id"] == 1
    assert get(url) == [{"id": 1, "type": "start", "file": "A/1.flac", "time": "2026-12-24T20:00:00+00:00",
                         "musicbrainz_trackid": "mbid", "listened": 0, "duration": 180.0}]


def test_returns_events_oldest_first(url):
    post(url, {"type": "finish", "file": "late", "time": "2026-12-24T21:00:00+00:00"})
    post(url, {"type": "start", "file": "early", "time": "2026-12-24T20:00:00+00:00"})

    assert files(get(url)) == ["early", "late"]


def test_time_defaults_to_now(url):
    _, stored = post(url, {"type": "start", "file": "A/1.flac"})

    assert datetime.fromisoformat(stored["time"]).tzinfo is not None


def test_times_are_stored_in_utc(url):
    _, stored = post(url, {"type": "start", "file": "A/1.flac", "time": "2026-12-24T21:00:00+01:00"})

    assert stored["time"] == "2026-12-24T20:00:00+00:00"


@pytest.mark.parametrize("event, error", [
    ({"type": "skip", "file": "A/1.flac"}, "type must be one of"),
    ({"type": "start"}, "file is required"),
    ({"type": "start", "file": "A/1.flac", "time": "yesterday"}, "ISO 8601"),
    ({"type": "start", "file": "A/1.flac", "time": "2026-12-24T20:00:00"}, "timezone"),
    (["not", "an", "object"], "JSON object"),
])
def test_refuses_invalid_events(url, event, error):
    status, body = post(url, event)

    assert status == 400
    assert error in body["error"]
    assert get(url) == []


def test_refuses_invalid_json(url):
    assert post(url, b"{not json") == (400, {"error": "invalid JSON"})


def test_unknown_paths_are_not_found(url):
    assert post(url, {"type": "start", "file": "A/1.flac"}, path="/plays")[0] == 404


def test_since_and_until_limit_the_time_range(url):
    for hour in (19, 20, 21, 22):
        post(url, {"type": "start", "file": f"{hour}h", "time": f"2026-12-24T{hour}:00:00+00:00"})

    query = "?since=2026-12-24T20:00:00%2B00:00&until=2026-12-24T22:00:00%2B00:00"
    assert files(get(url, query)) == ["20h", "21h"]  # since includes, until excludes


def test_since_accepts_z_for_utc(url):
    # The README's own example writes UTC as Z.
    post(url, {"type": "start", "file": "midnight", "time": "2026-12-01T00:00:00+00:00"})

    assert files(get(url, "?since=2026-12-01T00:00:00Z")) == ["midnight"]


def test_since_and_until_accept_other_timezones(url):
    post(url, {"type": "start", "file": "23:30 UTC", "time": "2026-11-30T23:30:00+00:00"})

    # Midnight in Zurich is 23:00 UTC.
    assert files(get(url, "?since=2026-12-01T00:00:00%2B01:00")) == ["23:30 UTC"]
    assert files(get(url, "?until=2026-12-01T00:00:00%2B01:00")) == []


@pytest.mark.parametrize("query", ["?since=yesterday", "?until=2026-12-01T00:00:00"])
def test_refuses_since_and_until_without_a_timezone(url, query):
    with pytest.raises(HTTPError) as error:
        get(url, query)

    assert error.value.code == 400


def test_events_survive_a_restart(database, url):
    post(url, {"type": "start", "file": "A/1.flac", "time": "2026-12-24T20:00:00+00:00"})

    assert files(Store(database).events()) == ["A/1.flac"]

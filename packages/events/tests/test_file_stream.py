"""The stream in a file (ROTATION_FM_EVENTS_FILE): NATS's stand-in for tests."""

from rotation_fm import events
from rotation_fm.events import Events
from rotation_fm.events.testing import FileStream


def test_events_are_added_and_read_back_by_app(tmp_path):
    stream = FileStream(tmp_path / "stream.jsonl")
    assert stream.setup() is True
    assert stream.setup() is False  # already made
    environ = {**stream.environ, "DJ_STATE": str(tmp_path / "dj")}
    Events("dj", environ=environ).record("skipped", album="Love Letters")
    Events("curator", environ={**stream.environ, "CURATOR_STATE": str(tmp_path / "c")}).record("generated")

    [skipped] = stream.read("dj")
    assert (skipped["app"], skipped["kind"], skipped["details"]) == ("dj", "skipped", {"album": "Love Letters"})
    assert [e["kind"] for e in stream.read()] == ["skipped", "generated"]


def test_away_the_events_wait_and_go_out_later(tmp_path, monkeypatch, capsys):
    stream = FileStream(tmp_path / "stream.jsonl")
    stream.setup()
    state = tmp_path / "dj"
    stream.away(monkeypatch)
    Events("dj", environ={**events.os.environ, "DJ_STATE": str(state)}).record("skipped")
    assert "could not record" in capsys.readouterr().err
    assert stream.read() == []

    monkeypatch.setenv("ROTATION_FM_EVENTS_FILE", str(stream.path))
    Events("dj", environ={**events.os.environ, "DJ_STATE": str(state)}).record("queued")
    assert [e["kind"] for e in stream.read("dj")] == ["skipped", "queued"]


def test_reading_a_stream_that_isnt_there_fails_like_nats_away(tmp_path):
    try:
        events.read(environ={"ROTATION_FM_EVENTS_FILE": str(tmp_path / "missing.jsonl")})
    except ConnectionError:
        return
    raise AssertionError("read a stream that isn't there")

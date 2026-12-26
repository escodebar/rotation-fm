"""Recording events: in the application's own database, never in its way."""

import datetime

from oldaq.music.events import Events, read

WINTER = datetime.timezone(datetime.timedelta(hours=1))


def friday_night():
    return datetime.datetime(2026, 12, 25, 22, 30, tzinfo=WINTER)


def events(tmp_path, **environ):
    return Events("dj", environ={"DJ_STATE": str(tmp_path / "dj"), **environ}, clock=friday_night)


def test_an_event_keeps_utc_and_the_local_offset(tmp_path):
    events(tmp_path).record("skipped", album={"artist": "Metronomy", "album": "Love Letters"})

    [event] = read(tmp_path / "dj" / "events.sqlite")
    assert (event["time"], event["utc_offset"]) == ("2026-12-25T21:30:00Z", 60)
    assert (event["kind"], event["result"]) == ("skipped", "done")
    assert event["details"] == {"album": {"artist": "Metronomy", "album": "Love Letters"}}


def test_events_are_added_in_order(tmp_path):
    log = events(tmp_path)
    log.record("played", playlist="Top 10")
    log.record("skipped", "nothing is playing")

    assert [(e["kind"], e["result"]) for e in read(tmp_path / "dj" / "events.sqlite")] == [
        ("played", "done"), ("skipped", "nothing is playing")]


def test_without_being_told_it_is_the_user_at_the_terminal(tmp_path):
    events(tmp_path).record("skipped")

    [event] = read(tmp_path / "dj" / "events.sqlite")
    assert event["who"].startswith("user:") and event["via"] == "terminal" and event["who_name"] is None


def test_an_application_running_it_says_who_is_acting(tmp_path):
    events(tmp_path, DJ_WHO="telegram:222", DJ_WHO_NAME="Ana (@ana)", DJ_VIA="telegram").record("skipped")

    [event] = read(tmp_path / "dj" / "events.sqlite")
    assert (event["who"], event["who_name"], event["via"]) == ("telegram:222", "Ana (@ana)", "telegram")


def test_the_database_is_private(tmp_path):
    events(tmp_path).record("skipped")

    assert (tmp_path / "dj").stat().st_mode & 0o777 == 0o700
    assert (tmp_path / "dj" / "events.sqlite").stat().st_mode & 0o777 == 0o600


def test_switched_off_it_records_nothing(tmp_path):
    events(tmp_path, DJ_EVENTS="off").record("skipped")

    assert not (tmp_path / "dj").exists()


def test_a_database_it_cannot_write_only_gets_a_warning_once(tmp_path, capsys):
    (tmp_path / "dj").write_text("a file where the folder should be")
    log = events(tmp_path)

    log.record("skipped")
    log.record("played")

    out, err = capsys.readouterr()
    assert out == ""
    assert err.count("dj: warning: could not record what happened") == 1


def test_an_application_acting_for_many_says_who_with_each_event(tmp_path):
    log = Events("telegram-bot", environ={"TELEGRAM_STATE": str(tmp_path / "bot")}, clock=friday_night,
                 prefix="TELEGRAM")

    log.record("highlighted", actor=("telegram:222", "Ana (@ana)", "telegram"), track="Track 3")

    [event] = read(tmp_path / "bot" / "events.sqlite")
    assert (event["who"], event["who_name"], event["via"]) == ("telegram:222", "Ana (@ana)", "telegram")
    assert event["details"] == {"track": "Track 3"}


def test_the_prefix_names_the_variables(tmp_path):
    Events("telegram-bot", environ={"TELEGRAM_STATE": str(tmp_path / "bot"), "TELEGRAM_EVENTS": "off"},
           prefix="TELEGRAM").record("highlighted")

    assert not (tmp_path / "bot").exists()

"""Turning MPD's player state into start, finish and interrupt events.

A track is finished only when it was heard to the end: listening time is
counted while MPD plays, so pausing or seeking forward doesn't add to it.
"""

from datetime import datetime, timedelta, timezone

from oldaq.music.listening_tracker import Tracker

T0 = datetime(2026, 12, 24, 20, 0, tzinfo=timezone.utc)


def at(seconds):
    return T0 + timedelta(seconds=seconds)


def song(n, duration=180.0, mbid=None):
    """MPD's currentsong for the n-th track in the queue."""
    entry = {"id": str(n), "file": f"Metronomy/Love Letters/{n:02}.flac", "duration": f"{duration:.3f}"}
    if mbid:
        entry["musicbrainz_trackid"] = mbid
    return entry


def kinds(events):
    return [(e["type"], e["file"].rsplit("/", 1)[-1]) for e in events]


def test_a_track_heard_to_the_end_is_finished_when_the_next_one_starts():
    tracker = Tracker()
    first = tracker.update(at(0), "play", song(1))
    second = tracker.update(at(180), "play", song(2))

    assert kinds(first) == [("start", "01.flac")]
    assert kinds(second) == [("finish", "01.flac"), ("start", "02.flac")]


def test_the_last_track_is_finished_when_playback_stops_at_the_end():
    tracker = Tracker()
    tracker.update(at(0), "play", song(1))

    assert kinds(tracker.update(at(180), "stop", None)) == [("finish", "01.flac")]


def test_stopping_mid_track_is_an_interrupt():
    tracker = Tracker()
    tracker.update(at(0), "play", song(1))

    assert kinds(tracker.update(at(60), "stop", song(1))) == [("interrupt", "01.flac")]


def test_jumping_to_another_track_is_an_interrupt():
    tracker = Tracker()
    tracker.update(at(0), "play", song(1))

    assert kinds(tracker.update(at(60), "play", song(5))) == [("interrupt", "01.flac"), ("start", "05.flac")]


def test_pausing_does_not_count_as_listening():
    tracker = Tracker()
    tracker.update(at(0), "play", song(1))
    tracker.update(at(100), "pause", song(1))
    tracker.update(at(3700), "play", song(1))  # an hour later

    events = tracker.update(at(3750), "play", song(2))  # 150s heard of 180s

    assert kinds(events)[0] == ("interrupt", "01.flac")
    assert events[0]["listened"] == 150.0


def test_a_pause_in_the_middle_still_finishes_the_track():
    tracker = Tracker()
    tracker.update(at(0), "play", song(1))
    tracker.update(at(100), "pause", song(1))
    tracker.update(at(3700), "play", song(1))

    assert kinds(tracker.update(at(3780), "play", song(2)))[0] == ("finish", "01.flac")


def test_seeking_forward_does_not_count_as_listening():
    # MPD reports a seek as a player change of the same song; the clock decides.
    tracker = Tracker()
    tracker.update(at(0), "play", song(1))
    tracker.update(at(10), "play", song(1))  # seeked to 2:50

    assert kinds(tracker.update(at(20), "play", song(2)))[0] == ("interrupt", "01.flac")


def test_up_to_a_second_short_still_counts_as_finished():
    # MPD and the tracker don't see the track change at exactly the same moment.
    tracker = Tracker()
    tracker.update(at(0), "play", song(1))

    assert kinds(tracker.update(at(179), "play", song(2)))[0] == ("finish", "01.flac")


def test_more_than_a_second_short_is_an_interrupt():
    tracker = Tracker()
    tracker.update(at(0), "play", song(1))

    assert kinds(tracker.update(at(178.5), "play", song(2)))[0] == ("interrupt", "01.flac")


def test_very_short_tracks_allow_only_a_tenth_of_their_length():
    # Regression: a 3s track counted as finished after 2.5s.
    tracker = Tracker()
    tracker.update(at(0), "play", song(1, duration=3))

    assert kinds(tracker.update(at(2.5), "play", song(2)))[0] == ("interrupt", "01.flac")


def test_a_track_without_a_length_is_never_finished():
    tracker = Tracker()
    tracker.update(at(0), "play", {"id": "1", "file": "http://radio.example/stream"})

    assert kinds(tracker.update(at(3600), "stop", None)) == [("interrupt", "stream")]


def test_a_song_that_was_only_paused_records_nothing():
    tracker = Tracker()

    assert tracker.update(at(0), "pause", song(1)) == []
    # Moving on to another track: no interrupt for the one never played.
    assert kinds(tracker.update(at(60), "play", song(2))) == [("start", "02.flac")]


def test_a_stopped_mpd_records_nothing():
    assert Tracker().update(at(0), "stop", song(1)) == []


def test_losing_mpd_closes_the_current_track():
    tracker = Tracker()
    tracker.update(at(0), "play", song(1))

    assert kinds(tracker.update(at(60), "stop", None)) == [("interrupt", "01.flac")]


def test_events_carry_what_the_history_stores():
    tracker = Tracker()
    tracker.update(at(0), "play", song(1, mbid="mbid-1"))

    (finish, _) = tracker.update(at(180), "play", song(2))

    assert finish == {
        "time": at(180).isoformat(),
        "type": "finish",
        "file": "Metronomy/Love Letters/01.flac",
        "musicbrainz_trackid": "mbid-1",
        "listened": 180.0,
        "duration": 180.0,
    }

from datetime import timedelta

from smart_playlists.listener import Tracker

from .helpers import NOW, key, song

A1 = song("a/1.flac", track="1", duration=200)
A2 = song("a/2.flac", track="2", duration=200)


def types(events):
    return [(e.type, e.file) for e in events]


def later(seconds):
    return NOW + timedelta(seconds=seconds)


def test_playing_a_track_records_start():
    events = Tracker().update(NOW, "play", A1, 0.0)
    assert types(events) == [("start", "a/1.flac")]
    assert events[0].album == key()
    assert events[0].track == "1"


def test_track_played_to_its_end_is_finished_when_the_next_starts():
    tracker = Tracker()
    tracker.update(NOW, "play", A1, 0.0)
    events = tracker.update(later(200), "play", A2, 0.0)
    assert types(events) == [("finish", "a/1.flac"), ("start", "a/2.flac")]


def test_switching_tracks_early_is_an_interrupt():
    tracker = Tracker()
    tracker.update(NOW, "play", A1, 0.0)
    events = tracker.update(later(30), "play", A2, 0.0)
    assert types(events) == [("interrupt", "a/1.flac"), ("start", "a/2.flac")]
    assert events[0].elapsed == 30.0


def test_pausing_does_not_count_as_listening_time():
    tracker = Tracker()
    tracker.update(NOW, "play", A1, 0.0)
    assert tracker.update(later(100), "pause", A1, 100.0) == []
    assert tracker.update(later(1000), "play", A1, 100.0) == []
    events = tracker.update(later(1050), "play", A2, 0.0)
    assert types(events)[0] == ("interrupt", "a/1.flac")
    assert events[0].elapsed == 150.0


def test_seeking_to_the_end_counts_as_finished():
    tracker = Tracker()
    tracker.update(NOW, "play", A1, 0.0)
    tracker.update(later(10), "play", A1, 199.0)
    events = tracker.update(later(11), "stop", None, None)
    assert types(events) == [("finish", "a/1.flac")]


def test_stopping_mid_track_is_an_interrupt():
    tracker = Tracker()
    tracker.update(NOW, "play", A1, 0.0)
    assert types(tracker.update(later(60), "stop", None, None)) == [("interrupt", "a/1.flac")]


def test_end_of_queue_finishes_the_last_track():
    tracker = Tracker()
    tracker.update(NOW, "play", A2, 0.0)
    assert types(tracker.update(later(201), "stop", None, None)) == [("finish", "a/2.flac")]


def test_repeating_the_same_track_finishes_and_starts_again():
    tracker = Tracker()
    tracker.update(NOW, "play", A1, 0.0)
    events = tracker.update(later(200), "play", A1, 0.5)
    assert types(events) == [("finish", "a/1.flac"), ("start", "a/1.flac")]


def test_changing_track_while_paused_starts_only_when_played():
    tracker = Tracker()
    tracker.update(NOW, "play", A1, 0.0)
    tracker.update(later(10), "pause", A1, 10.0)
    events = tracker.update(later(20), "pause", A2, 0.0)
    assert types(events) == [("interrupt", "a/1.flac")]
    assert tracker.update(later(30), "play", A2, 0.0)[0].type == "start"


def test_a_track_never_played_records_nothing():
    tracker = Tracker()
    tracker.update(NOW, "pause", A1, 0.0)
    assert tracker.update(later(10), "pause", A2, 0.0) == []


def test_short_tracks_need_more_than_the_tolerance_to_finish():
    tracker = Tracker()
    tracker.update(NOW, "play", song("short", duration=3), 0.0)
    assert types(tracker.update(later(1.5), "stop", None, None)) == [("interrupt", "short")]

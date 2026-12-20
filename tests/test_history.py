from smart_playlists.history import album_histories

from .helpers import at, listen

A = ["a/1", "a/2", "a/3"]
B = ["b/1", "b/2"]
TRACKS = {"A": A, "B": B}


def test_listening_to_every_track_in_order_is_a_play():
    events = listen("A", A, at(days=-1))
    history = album_histories(events, TRACKS)["A"]
    assert history.plays == [events[-1].time]
    assert history.skips == []


def test_playing_a_different_album_midway_is_a_skip():
    events = listen("A", A, at(days=-1), finish=1) + listen("B", B, at(hours=-1))
    histories = album_histories(events, TRACKS)
    assert histories["A"].skips == [at(hours=-1)]
    assert histories["A"].plays == []
    assert len(histories["B"].plays) == 1


def test_a_finished_album_followed_by_another_is_not_a_skip():
    events = listen("A", A, at(days=-1)) + listen("B", B, at(hours=-1))
    assert album_histories(events, TRACKS)["A"].skips == []


def test_stopping_and_resuming_later_is_still_a_play():
    first = listen("A", A[:2], at(days=-2))
    rest = listen("A", A[2:], at(days=-1))
    history = album_histories(first + rest, TRACKS)["A"]
    assert len(history.plays) == 1


def test_starting_over_from_the_first_track_is_not_a_skip():
    events = listen("A", A, at(days=-2), finish=1) + listen("A", A, at(days=-1))
    history = album_histories(events, TRACKS)["A"]
    assert history.skips == []
    assert len(history.plays) == 1


def test_tracks_out_of_order_are_not_a_play():
    events = listen("A", ["a/2", "a/1", "a/3"], at(days=-1))
    assert "A" not in album_histories(events, TRACKS)


def test_a_track_without_album_breaks_the_play_but_is_no_skip():
    events = (
        listen("A", A[:1], at(days=-1))
        + listen(None, ["single"], at(days=-1, minutes=10))
        + listen("A", A[1:], at(days=-1, minutes=20))
    )
    assert "A" not in album_histories(events, TRACKS)


def test_each_full_listen_counts():
    events = listen("A", A, at(days=-2)) + listen("A", A, at(days=-1))
    assert len(album_histories(events, TRACKS)["A"].plays) == 2

"""AirPlay 1: shairport-sync's messages, as an iPhone makes them, read as songs.

The sequences follow what was seen from a real iPhone (see the README):
each song's block twice, the previous song's block once more before the
next, and a pause ending the stream.
"""

from datetime import datetime, timedelta, timezone

from rotation_fm.airplay_tracker import AirPlay1

ZURICH = timezone(timedelta(hours=1))


class Phone:
    """Plays to the speaker; returns what the tracker made of it."""

    def __init__(self, dacp_id="7F6C7ECAC38A4C50"):
        self.tracker = AirPlay1()
        self.time = datetime(2026, 12, 31, 23, 0, tzinfo=ZURICH)
        self.dacp_id = dacp_id
        self.events = []

    def wait(self, seconds):
        self.time += timedelta(seconds=seconds)

    def send(self, name, value="--"):
        self.events += self.tracker.message(self.time, name, value)

    def connect(self):
        for name, value in [("client_ip", "fe80::1"), ("active_remote_id", "3167367366"),
                            ("dacp_id", self.dacp_id), ("active", "1"), ("active_start", "--"),
                            ("playing", "1"), ("play_start", "--"), ("play_resume", "--")]:
            self.send(name, value)

    def block(self, track_id, title="--", artist="--", album="--"):
        self.send("track_id", track_id)
        for name, value in [("album", album), ("artist", artist), ("genre", "--"), ("title", title)]:
            self.send(name, value)

    def song(self, track_id, title, previous=None):
        if previous:
            self.block(*previous)  # the previous song's, once more
        for _ in range(2):
            self.block(track_id, title, "Metronomy", "Love Letters")
        return (track_id, title, "Metronomy", "Love Letters")

    def stop_stream(self):
        self.send("playing", "0")
        self.send("play_end")

    def seen(self):
        return [(e["kind"], e["details"].get("title"), e["details"].get("listened"), e["details"].get("paused"))
                for e in self.events]


def test_songs_one_after_another():
    phone = Phone()
    phone.connect()
    one = phone.song("AAAA", "The Upsetter")
    phone.wait(200)
    phone.song("BBBB", "Love Letters", previous=one)

    assert phone.seen() == [("started", "The Upsetter", None, None),
                            ("ended", "The Upsetter", 200.0, None),
                            ("started", "Love Letters", None, None)]
    ended = phone.events[1]
    assert ended["details"] == {"title": "The Upsetter", "artist": "Metronomy", "album": "Love Letters",
                                "listened": 200.0, "reason": "another song"}


def test_each_event_says_which_device():
    phone = Phone(dacp_id="7F6C7ECAC38A4C50")
    phone.connect()
    phone.song("AAAA", "The Upsetter")

    assert phone.events[0]["who"] == "airplay:7F6C7ECAC38A4C50"


def test_a_pause_ends_the_stream_and_the_same_song_resumes_it():
    phone = Phone()
    phone.connect()
    phone.song("AAAA", "The Upsetter")
    phone.wait(2)
    phone.stop_stream()
    phone.wait(10)
    phone.send("active_end")
    phone.wait(770)
    phone.connect()
    phone.wait(2)
    one = phone.song("AAAA", "The Upsetter")
    phone.wait(198)
    phone.song("BBBB", "Love Letters", previous=one)

    assert phone.seen() == [("started", "The Upsetter", None, None),
                            ("paused", "The Upsetter", None, None),
                            ("resumed", "The Upsetter", None, 782.0),
                            ("ended", "The Upsetter", 200.0, None),
                            ("started", "Love Letters", None, None)]


def test_no_song_ends_the_one_playing():
    phone = Phone()
    phone.connect()
    phone.song("AAAA", "The Upsetter")
    phone.wait(90)
    phone.block("0000000000000000")
    phone.wait(2)
    phone.stop_stream()

    assert phone.seen() == [("started", "The Upsetter", None, None), ("ended", "The Upsetter", 90.0, None)]
    assert phone.events[1]["details"]["reason"] == "stopped"


def test_a_paused_song_followed_by_another_just_ended_when_it_was_paused():
    phone = Phone()
    phone.connect()
    phone.song("AAAA", "The Upsetter")
    phone.wait(60)
    phone.stop_stream()
    paused_at = phone.time
    phone.wait(600)
    phone.connect()
    phone.song("BBBB", "Love Letters")

    assert phone.seen() == [("started", "The Upsetter", None, None),
                            ("ended", "The Upsetter", 60.0, None),
                            ("started", "Love Letters", None, None)]
    ended = phone.events[1]
    assert (ended["time"], ended["details"]["reason"]) == (paused_at, "stopped")


def test_sound_without_song_information_is_not_recorded():
    mac = Phone(dacp_id="80CD21E46B3CCC4B")
    mac.connect()
    mac.block("0000000000000000")
    mac.wait(3600)
    mac.stop_stream()

    assert mac.events == []


def test_empty_fields_are_left_out():
    phone = Phone()
    phone.connect()
    phone.block("AAAA", "The Upsetter")

    assert phone.events[0]["details"] == {"title": "The Upsetter"}


def test_each_event_has_no_name():
    phone = Phone()
    phone.connect()
    phone.song("AAAA", "The Upsetter")

    assert phone.events[0]["who_name"] is None


def test_another_device_ends_a_paused_song():
    phone = Phone(dacp_id="7F6C7ECAC38A4C50")
    phone.connect()
    phone.song("AAAA", "The Upsetter")
    phone.wait(60)
    phone.stop_stream()
    paused_at = phone.time
    phone.wait(30)
    phone.dacp_id = "80CD21E46B3CCC4B"  # a Mac, with its sound
    phone.connect()

    assert phone.seen() == [("started", "The Upsetter", None, None), ("ended", "The Upsetter", 60.0, None)]
    assert phone.events[1]["time"] == paused_at

"""AirPlay 2: shairport-sync's messages, as an iPhone makes them, read as songs.

The sequences follow a recorded session (see the README): album, title and
artist, repeated, no track_id; the device's id and name with each stream;
some skips restarting the stream within a second.
"""

from datetime import datetime, timedelta, timezone

from rotation_fm.airplay_tracker import AirPlay2

ZURICH = timezone(timedelta(hours=1))


class Phone:
    def __init__(self, device_id="92:03:F7:2C:22:F9", name="Joe's iPhone"):
        self.tracker = AirPlay2()
        self.time = datetime(2027, 1, 1, 10, 0, tzinfo=ZURICH)
        self.device_id, self.name = device_id, name
        self.events = []

    def wait(self, seconds):
        self.time += timedelta(seconds=seconds)

    def send(self, name, value="--"):
        self.events += self.tracker.message(self.time, name, value)

    def connect(self):
        for name, value in [("client_ip", "fe80::1"), ("active", "1"), ("active_start", "--"),
                            ("playing", "1"), ("play_start", "--"), ("client_name", self.name),
                            ("client_device_id", self.device_id), ("client_model", "iPhone14,4"),
                            ("client_mac_address", "98:50:2E:51:B5:76"), ("playing", "1"),
                            ("play_resume", "--"), ("stream_type", "Realtime")]:
            self.send(name, value)

    def block(self, title, album="Love Letters", artist="Metronomy", order=("album", "title", "artist")):
        values = {"album": album, "title": title, "artist": artist}
        for name in order:
            self.send(name, values[name])

    def song(self, title, previous=None):
        if previous:
            self.block(previous)  # the previous song's, once more
        for _ in range(2):
            self.block(title)

    def stop_stream(self):
        self.send("playing", "0")
        self.send("play_end")

    def seen(self):
        return [(e["kind"], e["details"].get("title"), e["details"].get("listened"), e["details"].get("paused"))
                for e in self.events]


def test_songs_one_after_another():
    phone = Phone()
    phone.connect()
    phone.song("The Upsetter")
    phone.wait(200)
    phone.song("Love Letters", previous="The Upsetter")

    assert phone.seen() == [("started", "The Upsetter", None, None),
                            ("ended", "The Upsetter", 200.0, None),
                            ("started", "Love Letters", None, None)]
    assert phone.events[1]["details"] == {"title": "The Upsetter", "artist": "Metronomy", "album": "Love Letters",
                                          "listened": 200.0, "reason": "another song"}


def test_each_event_says_which_device_by_id_and_name():
    phone = Phone(device_id="92:03:F7:2C:22:F9", name="Joe's iPhone")
    phone.connect()
    phone.song("The Upsetter")

    assert (phone.events[0]["who"], phone.events[0]["who_name"]) == ("airplay:92:03:F7:2C:22:F9", "Joe's iPhone")


def test_a_skip_that_restarts_the_stream_is_not_a_pause():
    phone = Phone()
    phone.connect()
    phone.song("The Upsetter")
    phone.wait(7)
    phone.song("Love Letters", previous="The Upsetter")
    phone.wait(1)
    phone.stop_stream()
    phone.wait(1)
    phone.connect()
    phone.block("Love Letters")
    phone.wait(120)
    phone.song("Month of Sundays", previous="Love Letters")

    assert phone.seen() == [("started", "The Upsetter", None, None),
                            ("ended", "The Upsetter", 7.0, None),
                            ("started", "Love Letters", None, None),
                            ("ended", "Love Letters", 121.0, None),
                            ("started", "Month of Sundays", None, None)]


def test_a_pause_and_playing_again():
    phone = Phone()
    phone.connect()
    phone.song("The Upsetter")
    phone.wait(30)
    phone.stop_stream()
    phone.wait(300)
    phone.connect()
    phone.block("The Upsetter")

    assert phone.seen() == [("started", "The Upsetter", None, None),
                            ("paused", "The Upsetter", None, None),
                            ("resumed", "The Upsetter", None, 300.0)]


def test_another_device_ends_a_paused_song():
    phone = Phone()
    phone.connect()
    phone.song("The Upsetter")
    phone.wait(60)
    phone.stop_stream()
    paused_at = phone.time
    phone.wait(11)
    mac = Phone(device_id="A6:25:5C:6C:9B:23", name="macbook")
    mac.tracker, mac.time = phone.tracker, phone.time
    mac.connect()

    assert phone.seen() + mac.seen() == [("started", "The Upsetter", None, None),
                                         ("ended", "The Upsetter", 60.0, None)]
    assert mac.events[0]["time"] == paused_at


def test_the_fields_may_come_in_another_order():
    phone = Phone()
    phone.connect()
    phone.block("The Upsetter", order=("title", "artist", "album"))
    phone.block("The Upsetter")

    assert phone.seen() == [("started", "The Upsetter", None, None)]


def test_sound_without_song_information_is_not_recorded():
    mac = Phone(device_id="A6:25:5C:6C:9B:23", name="macbook")
    mac.connect()
    mac.wait(80)
    mac.stop_stream()

    assert mac.events == []

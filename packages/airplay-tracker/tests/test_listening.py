"""For real: shairport-sync's messages over MQTT to NATS, the tracker
listening on airplay.>, its events in the stream."""

import asyncio
import threading
import time
from urllib.parse import urlsplit

import paho.mqtt.client as mqtt
import pytest

from rotation_fm.airplay_tracker import follow
from rotation_fm.events import Broker as Where, Events
from rotation_fm.events.testing import Broker


@pytest.fixture(scope="module")
def broker(tmp_path_factory):
    with Broker(tmp_path_factory.mktemp("nats")) as broker:
        broker.setup()
        yield broker


@pytest.fixture
def tracker(tmp_path, broker):
    """The tracker, listening, in a thread of its own."""
    events = Events("airplay-tracker", environ={**broker.environ, "AIRPLAY_TRACKER_STATE": str(tmp_path)})
    loop, ready = asyncio.new_event_loop(), threading.Event()

    async def run():
        listening = asyncio.Event()
        task = asyncio.ensure_future(follow(Where.from_environ(broker.environ), events, ready=listening))
        await listening.wait()
        ready.set()
        try:
            await task
        except asyncio.CancelledError:  # the test is over
            pass

    thread = threading.Thread(target=lambda: loop.run_until_complete(run()), daemon=True)
    thread.start()
    assert ready.wait(10)
    yield
    for task in asyncio.all_tasks(loop):
        loop.call_soon_threadsafe(task.cancel)
    thread.join(10)


def shairport_sync(broker, messages):
    """Publish as shairport-sync does: topic airplay/<field>, one value each."""
    where = urlsplit(broker.environ["ROTATION_FM_MQTT"])
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="Rotation\u00a0FM")
    client.connect(where.hostname, where.port)
    client.loop_start()
    for name, value in messages:
        client.publish(f"airplay/{name}", value, qos=0).wait_for_publish()
    client.loop_stop()
    client.disconnect()


def block(track_id, title):
    return [("track_id", track_id), ("album", "Love Letters"), ("artist", "Metronomy"),
            ("genre", "--"), ("title", title)]


def test_a_song_played_from_a_phone_is_recorded(broker, tracker):
    shairport_sync(broker, [("dacp_id", "7F6C7ECAC38A4C50"), ("play_start", "--")]
                   + block("AAAA", "The Upsetter") * 2)
    time.sleep(1)
    shairport_sync(broker, block("0000000000000000", "--") + [("play_end", "--")])

    deadline = time.monotonic() + 10
    while len(recorded := broker.read("airplay-tracker")) < 2 and time.monotonic() < deadline:
        time.sleep(0.2)
    started, ended = recorded
    assert (started["kind"], started["who"], started["who_name"], started["via"]) == (
        "started", "airplay:7F6C7ECAC38A4C50", None, "airplay")
    assert started["details"] == {"title": "The Upsetter", "artist": "Metronomy", "album": "Love Letters"}
    assert (ended["kind"], ended["details"]["reason"]) == ("ended", "stopped")
    assert ended["details"]["listened"] >= 1.0

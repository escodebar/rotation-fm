"""For real: shairport-sync's messages over MQTT to NATS, the tracker
listening on airplay.>, its events in the stream."""

import asyncio
import threading
import time
from urllib.parse import urlsplit

import paho.mqtt.client as mqtt
import pytest

from rotation_fm.airplay_tracker import READERS, follow
from rotation_fm.events import Broker as Where, Events
from rotation_fm.events.testing import Broker


@pytest.fixture(scope="module")
def broker(tmp_path_factory):
    with Broker(tmp_path_factory.mktemp("nats")) as broker:
        broker.setup()
        yield broker


@pytest.fixture(params=[1, 2], ids=["AirPlay 1", "AirPlay 2"])
def version(request):
    return request.param


@pytest.fixture
def tracker(tmp_path, broker, version):
    """The tracker, listening, in a thread of its own."""
    broker.empty()
    events = Events("airplay-tracker", environ={**broker.environ, "AIRPLAY_TRACKER_STATE": str(tmp_path)})
    loop, ready = asyncio.new_event_loop(), threading.Event()

    async def run():
        listening = asyncio.Event()
        task = asyncio.ensure_future(follow(Where.from_environ(broker.environ), events, READERS[version](), ready=listening))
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


def block(version, track_id, title):
    if version == 1:
        return [("track_id", track_id), ("album", "Love Letters"), ("artist", "Metronomy"),
                ("genre", "--"), ("title", title)]
    return [("album", "Love Letters" if title != "--" else "--"), ("title", title),
            ("artist", "Metronomy" if title != "--" else "--")]


def who(version):
    if version == 1:
        return [("dacp_id", "7F6C7ECAC38A4C50")], ("airplay:7F6C7ECAC38A4C50", None)
    return [("client_name", "Joe's iPhone"), ("client_device_id", "92:03:F7:2C:22:F9")], (
        "airplay:92:03:F7:2C:22:F9", "Joe's iPhone")


def test_a_song_played_from_a_phone_is_recorded(broker, tracker, version):
    device, (who_id, who_name) = who(version)
    shairport_sync(broker, [("play_start", "--")] + device + block(version, "AAAA", "The Upsetter") * 2)
    time.sleep(1)
    shairport_sync(broker, block(version, "0000000000000000", "--") + [("play_end", "--")])

    deadline = time.monotonic() + 10
    while len(recorded := broker.read("airplay-tracker")) < 2 and time.monotonic() < deadline:
        time.sleep(0.2)
    started, ended = recorded
    assert (started["kind"], started["who"], started["who_name"], started["via"]) == (
        "started", who_id, who_name, "airplay")
    assert started["details"] == {"title": "The Upsetter", "artist": "Metronomy", "album": "Love Letters"}
    assert (ended["kind"], ended["details"]["reason"]) == ("ended", "stopped")
    assert ended["details"]["listened"] >= 1.0

"""A real NATS for tests, with JetStream, MQTT and the stream: start one per
test session, empty it before each test.

    with Broker(tmp_path) as broker:
        environ = broker.environ  # ROTATION_FM_MQTT and ROTATION_FM_NATS
"""

import asyncio
import json
import socket
import subprocess
import time
from pathlib import Path

from oldaq.music import events


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Broker:
    def __init__(self, directory, users=None):
        """users: [{"user": ..., "password": ...}] if NATS asks for one."""
        self.directory = Path(directory)
        self.port, self.mqtt_port = free_port(), free_port()
        self.users = users
        self.environ = {"ROTATION_FM_NATS": f"nats://127.0.0.1:{self.port}",
                        "ROTATION_FM_MQTT": f"mqtt://127.0.0.1:{self.mqtt_port}"}

    def start(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        config = {"server_name": "rotation-fm-test", "host": "127.0.0.1", "port": self.port,
                  "jetstream": {"store_dir": str(self.directory / "jetstream")},
                  "mqtt": {"host": "127.0.0.1", "port": self.mqtt_port}}
        if self.users:
            config["authorization"] = {"users": self.users}
        (self.directory / "nats.conf").write_text(json.dumps(config))
        self.log = open(self.directory / "nats.log", "w")
        self.process = subprocess.Popen(["nats-server", "-c", str(self.directory / "nats.conf")],
                                        stdout=self.log, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 10
        while not self.listening():
            if time.monotonic() > deadline or self.process.poll() is not None:
                raise RuntimeError(f"NATS didn't start: {(self.directory / 'nats.log').read_text()}")
            time.sleep(0.05)
        return self

    def listening(self):
        for port in (self.port, self.mqtt_port):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            except OSError:
                return False
        return True

    def stop(self):
        self.process.terminate()
        self.process.wait(10)
        self.log.close()

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

    def setup(self, environ=None):
        return events.setup({**self.environ, **(environ or {})})

    def empty(self, environ=None):
        """A fresh stream for the next test."""
        asyncio.run(self._empty(events.Broker.from_environ({**self.environ, **(environ or {})})))
        self.setup(environ)

    @staticmethod
    async def _empty(broker):
        from nats.js.errors import NotFoundError

        client = await events.connect(broker)
        try:
            await client.jetstream().delete_stream(events.STREAM)
        except NotFoundError:
            pass
        finally:
            await client.close()

    def read(self, app=None):
        return events.read(app=app, environ=self.environ)


# Fixtures for a component's tests: `from oldaq.music.events.testing import nats, broker`
# in its conftest.py, then ask for `broker` (or make it autouse there).
try:
    import pytest
except ImportError:  # not testing
    pass
else:
    @pytest.fixture(scope="session")
    def nats(tmp_path_factory):
        """One real NATS for the whole test session."""
        with Broker(tmp_path_factory.mktemp("nats")) as broker:
            yield broker

    @pytest.fixture
    def broker(nats, monkeypatch):
        """NATS with an empty stream, where this process and the commands it
        runs publish (ROTATION_FM_MQTT, ROTATION_FM_NATS)."""
        nats.empty()
        for name, value in nats.environ.items():
            monkeypatch.setenv(name, value)
        return nats

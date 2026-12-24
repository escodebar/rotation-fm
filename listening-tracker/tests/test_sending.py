"""Events reach the listening history, also after it was away for a while."""

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from oldaq.music.listening_tracker import History


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def port():
    return free_port()


@pytest.fixture
def received():
    return []


@pytest.fixture
def start_history(port, received):
    """Start a stand-in listening history that collects what it receives."""
    servers = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(201)
            self.end_headers()

        def log_message(self, *args):
            pass

    def start():
        server = HTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def event(n):
    return {"type": "finish", "file": f"{n:02}.flac"}


def test_events_are_posted_to_the_history(port, received, start_history):
    start_history()
    history = History(f"http://127.0.0.1:{port}/")

    history.send([event(1), event(2)])

    assert received == [("/events", event(1)), ("/events", event(2))]
    assert history.pending == []


def test_events_wait_while_the_history_is_away_and_arrive_in_order(port, received, start_history):
    history = History(f"http://127.0.0.1:{port}")

    history.send([event(1)])
    history.send([event(2)])
    assert history.pending == [event(1), event(2)]

    start_history()
    history.send([event(3)])

    assert [body for _, body in received] == [event(1), event(2), event(3)]
    assert history.pending == []

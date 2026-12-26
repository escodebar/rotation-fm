"""Listening History: stores listening events and serves them over HTTP.

Storage is an implementation detail (currently SQLite); other components
only use the HTTP API described in the README.
"""

from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import json
import logging
import os
import sqlite3
import threading

log = logging.getLogger(__name__)

DEFAULT_URL = "http://localhost:8737"
FIELDS = ("time", "type", "file", "musicbrainz_trackid", "listened", "duration")
TRACK_TYPES = ("start", "finish", "interrupt", "pause", "resume", "seek")
TYPES = TRACK_TYPES + ("volume", "lost MPD", "found MPD")

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id                  INTEGER PRIMARY KEY,
    time                TEXT NOT NULL,
    type                TEXT NOT NULL,
    file                TEXT NOT NULL,
    musicbrainz_trackid TEXT,
    listened            REAL,
    duration            REAL,
    utc_offset          INTEGER,  -- minutes; NULL for events from before it was kept
    details             TEXT      -- JSON: the event's other fields
);
CREATE INDEX IF NOT EXISTS events_time ON events (time);
"""
ADDED = {"utc_offset": "INTEGER", "details": "TEXT"}  # columns a database made earlier lacks


class Store:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path, check_same_thread=False)
        self.connection.executescript(SCHEMA)
        columns = {row[1] for row in self.connection.execute("PRAGMA table_info(events)")}
        for column, kind in ADDED.items():
            if column not in columns:
                self.connection.execute(f"ALTER TABLE events ADD COLUMN {column} {kind}")
        self.connection.commit()
        self.lock = threading.Lock()

    def add(self, event):
        details = {k: v for k, v in event.items() if k not in FIELDS + ("id", "utc_offset")}
        columns = FIELDS + ("utc_offset", "details")
        with self.lock, self.connection:
            cursor = self.connection.execute(
                f"INSERT INTO events ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                # Events about no track: an empty file (databases made earlier require one).
                [event.get(field) or ("" if field == "file" else event.get(field)) for field in FIELDS]
                + [event.get("utc_offset"), json.dumps(details) if details else None],
            )
        return cursor.lastrowid

    def events(self, since=None, until=None):
        query, params = f"SELECT id, {', '.join(FIELDS)}, utc_offset, details FROM events WHERE 1=1", []
        if since:
            query, params = query + " AND time >= ?", params + [since]
        if until:
            query, params = query + " AND time < ?", params + [until]
        with self.lock:
            rows = self.connection.execute(query + " ORDER BY time, id", params).fetchall()
        events = []
        for row in rows:
            *fields, details = row
            event = {**json.loads(details or "{}"), **dict(zip(("id",) + FIELDS + ("utc_offset",), fields))}
            event["file"] = event["file"] or None
            events.append(event)
        return events


def utc(time):
    """An ISO 8601 timestamp with timezone, as stored: in UTC. Times are compared
    as text, so they must all be written the same way."""
    parsed = datetime.fromisoformat(time)
    if parsed.tzinfo is None:
        raise ValueError("timezone missing")
    return parsed.astimezone(timezone.utc).isoformat()


def validate(event):
    """Return an error message, or None if the event is acceptable."""
    if not isinstance(event, dict):
        return "expected a JSON object"
    if event.get("type") not in TYPES:
        return f"type must be one of {', '.join(TYPES)}"
    if event["type"] in TRACK_TYPES and not event.get("file"):
        return "file is required"
    time = event.get("time")
    if time is None:
        parsed = datetime.now().astimezone()
    else:
        try:
            parsed = datetime.fromisoformat(time)
        except (TypeError, ValueError):
            return "time must be an ISO 8601 timestamp"
        if parsed.tzinfo is None:
            return "time must include a timezone"
    event["time"] = parsed.astimezone(timezone.utc).isoformat()
    event["utc_offset"] = int(parsed.utcoffset().total_seconds() // 60)  # where it happened
    return None


def handler(store):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            if url.path != "/events":
                return self.reply(404, {"error": "not found"})
            query = {k: v[-1] for k, v in parse_qs(url.query).items()}
            try:
                since, until = (utc(query[k]) if query.get(k) else None for k in ("since", "until"))
            except ValueError:
                return self.reply(400, {"error": "since and until must be ISO 8601 timestamps with a timezone"})
            self.reply(200, store.events(since, until))

        def do_POST(self):
            if urlsplit(self.path).path != "/events":
                return self.reply(404, {"error": "not found"})
            try:
                length = int(self.headers.get("Content-Length", 0))
                event = json.loads(self.rfile.read(length))
            except ValueError:
                return self.reply(400, {"error": "invalid JSON"})
            if error := validate(event):
                return self.reply(400, {"error": error})
            event["id"] = store.add(event)
            self.reply(201, event)

        def reply(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *args):
            log.info("%s %s", self.address_string(), format % args)

    return Handler


def default_db():
    data_home = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(data_home) / "rotation-fm" / "listening-history.db"


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    url = urlsplit(os.environ.get("LISTENING_HISTORY_URL", DEFAULT_URL))
    path = os.environ.get("LISTENING_HISTORY_DB") or default_db()
    server = ThreadingHTTPServer((url.hostname, url.port or 80), handler(Store(path)))
    log.info("serving %s on %s:%s", path, url.hostname, url.port)
    server.serve_forever()

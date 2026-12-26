"""Events: each application's own log of what it did, in its own SQLite
database. Recording never gets in the application's way."""

import datetime
import getpass
import json
import os
import sqlite3
import sys
from pathlib import Path

SCHEMA = """
create table if not exists events (
    id integer primary key,
    time text not null,         -- UTC, ISO 8601
    utc_offset integer not null, -- minutes ahead of UTC where it happened
    kind text not null,
    result text not null,
    who text not null,
    who_name text,
    via text not null,
    details text not null       -- JSON
)
"""


def now():
    return datetime.datetime.now().astimezone()


class Events:
    """The events of one application, e.g. Events("dj"): kept in
    $DJ_STATE/events.sqlite, off with DJ_EVENTS=off, and acting for whoever
    DJ_WHO, DJ_WHO_NAME and DJ_VIA name (the user, at the terminal, if unset)."""

    def __init__(self, app, environ=None, clock=now, prefix=None):
        environ = os.environ if environ is None else environ
        prefix = prefix or app.upper().replace("-", "_")
        self.app, self.clock = app, clock
        self.enabled = environ.get(f"{prefix}_EVENTS", "on").lower() not in ("off", "0", "no", "false")
        state = environ.get(f"{prefix}_STATE") or Path.home() / ".local/share/rotation-fm" / app
        self.path = Path(state) / "events.sqlite"
        self.who = environ.get(f"{prefix}_WHO") or f"user:{user()}"
        self.who_name = environ.get(f"{prefix}_WHO_NAME") or None
        self.via = environ.get(f"{prefix}_VIA") or "terminal"
        self.warned = False

    def actor(self):
        return self.who, self.who_name, self.via

    def record(self, kind, result="done", *, actor=None, **details):
        """Add an event; on any trouble, warn once and carry on. actor is
        (who, name, via), for an application acting for many people."""
        if not self.enabled:
            return
        try:
            moment = self.clock()
            offset = moment.utcoffset() or datetime.timedelta(0)
            utc = moment.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fresh = not self.path.exists()
            database = sqlite3.connect(self.path, timeout=5)
            try:
                if fresh:
                    os.chmod(self.path, 0o600)
                with database:
                    database.execute(SCHEMA)
                    database.execute(
                        "insert into events (time, utc_offset, kind, result, who, who_name, via, details)"
                        " values (?, ?, ?, ?, ?, ?, ?, ?)",
                        (utc, int(offset.total_seconds() // 60), kind, result, *(actor or self.actor()),
                         json.dumps(details, ensure_ascii=False)))
            finally:
                database.close()
        except Exception as error:  # never in the way
            if not self.warned:
                print(f"{self.app}: warning: could not record what happened ({error})", file=sys.stderr)
                self.warned = True


def user():
    try:
        return getpass.getuser()
    except Exception:
        return str(os.getuid())


def read(path):
    """The events in a database, oldest first, as dicts (for tests and tools)."""
    database = sqlite3.connect(path)
    database.row_factory = sqlite3.Row
    try:
        rows = database.execute("select * from events order by id").fetchall()
    finally:
        database.close()
    return [dict(row, details=json.loads(row["details"])) for row in rows]

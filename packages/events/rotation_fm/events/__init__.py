"""Events: what happened, published to NATS over MQTT and kept there in one
stream, which readers replay. Recording never gets in the application's way.
See the README."""

import asyncio
import contextlib
import datetime
import fcntl
import getpass
import json
import os
import re
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

STREAM = "ROTATION_FM"
SUBJECTS = "rotation-fm.>"
TIMEOUT = 5  # seconds to reach NATS, and for it to take an event


def now():
    return datetime.datetime.now().astimezone()


def utc_time(moment):
    """As events carry it: UTC, to the millisecond, with Z."""
    utc = moment.astimezone(datetime.timezone.utc)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03}Z"


def slug(kind):
    """A kind as a topic level: set volume -> set-volume."""
    return re.sub(r"[^a-z0-9_-]+", "-", kind.lower()).strip("-") or "event"


def topic(event):
    return f"rotation-fm/{event['app']}/{slug(event['kind'])}"


def subject(event):
    return topic(event).replace("/", ".")


@dataclass
class Broker:
    """Where NATS is, and how to sign in: from ROTATION_FM_* (see the README)."""
    mqtt: str = "mqtt://localhost:1883"
    nats: str = "nats://localhost:4222"
    user: str | None = None
    password_file: str | None = None
    file: str | None = None  # for tests: the stream is this file, not NATS

    @classmethod
    def from_environ(cls, environ=None):
        environ = os.environ if environ is None else environ
        return cls(mqtt=environ.get("ROTATION_FM_MQTT") or cls.mqtt,
                   nats=environ.get("ROTATION_FM_NATS") or cls.nats,
                   user=environ.get("ROTATION_FM_EVENTS_USER") or None,
                   password_file=environ.get("ROTATION_FM_EVENTS_PASSWORD_FILE") or None,
                   file=environ.get("ROTATION_FM_EVENTS_FILE") or None)

    def password(self):
        if self.password_file is None:
            return None
        with open(self.password_file) as file:
            return file.read().strip()


class Events:
    """The events of one application, e.g. Events("dj"): published as
    rotation-fm/dj/<kind>, off with DJ_EVENTS=off, waiting in
    $DJ_STATE/unsent.jsonl while NATS is away, and acting for whoever DJ_WHO,
    DJ_WHO_NAME and DJ_VIA name (the user, at the terminal, if unset)."""

    def __init__(self, app, environ=None, clock=now, prefix=None):
        environ = os.environ if environ is None else environ
        prefix = prefix or app.upper().replace("-", "_")
        self.app, self.clock = app, clock
        self.enabled = environ.get(f"{prefix}_EVENTS", "on").lower() not in ("off", "0", "no", "false")
        state = environ.get(f"{prefix}_STATE") or Path.home() / ".local/share/rotation-fm" / app
        self.spool = Path(state) / "unsent.jsonl"
        self.broker = Broker.from_environ(environ)
        self.who = environ.get(f"{prefix}_WHO") or f"user:{user()}"
        self.who_name = environ.get(f"{prefix}_WHO_NAME") or None
        self.via = environ.get(f"{prefix}_VIA") or "terminal"
        self.warned = False

    def actor(self):
        return self.who, self.who_name, self.via

    def record(self, kind, result="done", *, actor=None, at=None, **details):
        """Publish an event; on any trouble, keep it for later, warn once and
        carry on. actor is (who, name, via), for an application acting for
        many people; at is when it happened, if not now."""
        if not self.enabled:
            return
        try:
            moment = at or self.clock()
            offset = moment.utcoffset() or datetime.timedelta(0)
            who, who_name, via = actor or self.actor()
            event = {"time": utc_time(moment), "utc_offset": int(offset.total_seconds() // 60),
                     "app": self.app, "kind": kind, "result": result,
                     "who": who, "who_name": who_name, "via": via, "details": details}
            json.dumps(event)
        except Exception as error:  # never in the way
            return self.warn(error)
        self.send(event)

    def send(self, event):
        """Send what waited, then the event; keep what couldn't be sent."""
        try:
            with self.waiting() as waiting:
                pending = waiting + [event]
                sent, error = publish(self.broker, pending)
                if sent < len(pending) or waiting:
                    self.keep(pending[sent:])
        except Exception as error:  # never in the way
            return self.warn(error)
        if error is not None:
            self.warn(error)

    @contextlib.contextmanager
    def waiting(self):
        """The events waiting to be sent; others wait meanwhile, so none is sent twice."""
        if not self.spool.exists():
            self.lock = None
            yield []
            return
        with open(self.spool, "r+") as spool:
            fcntl.flock(spool, fcntl.LOCK_EX)
            self.lock = spool
            yield [json.loads(line) for line in spool if line.strip()]
            self.lock = None

    def keep(self, events):
        if self.lock is not None:
            self.lock.seek(0)
            self.lock.truncate()
            self.lock.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in events)
            return
        self.spool.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor = os.open(self.spool, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with open(descriptor, "a") as spool:
            fcntl.flock(spool, fcntl.LOCK_EX)
            spool.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in events)

    def warn(self, error):
        if not self.warned:
            print(f"{self.app}: warning: could not record what happened ({error})", file=sys.stderr)
            self.warned = True


def publish(broker, events):
    """Publish events over MQTT, in order, each acknowledged by NATS. Return how
    many were sent, and the error that stopped the rest (or None)."""
    if not events:
        return 0, None
    if broker.file:
        try:
            append(broker.file, events)
        except OSError as error:
            return 0, error
        return len(events), None
    import paho.mqtt.client as mqtt

    url = urlsplit(broker.mqtt)
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="", clean_session=True)
    client.connect_timeout = TIMEOUT
    if broker.user:
        client.username_pw_set(broker.user, broker.password())
    connected, refused = threading.Event(), []

    def on_connect(client, userdata, flags, reason, properties):
        if reason.is_failure:
            refused.append(str(reason))
        connected.set()

    client.on_connect = on_connect
    sent = 0
    try:
        client.connect(url.hostname or "localhost", url.port or 1883, keepalive=30)
        client.loop_start()
        try:
            if not connected.wait(TIMEOUT) or refused:
                raise ConnectionError(f"NATS refused: {refused[0]}" if refused else "NATS didn't answer")
            for event in events:
                info = client.publish(topic(event), json.dumps(event, ensure_ascii=False), qos=1)
                info.wait_for_publish(TIMEOUT)
                if not info.is_published():
                    raise ConnectionError("NATS didn't take the event")
                sent += 1
        finally:
            client.disconnect()
            client.loop_stop()
    except Exception as error:
        return sent, error
    return sent, None


# --- The stream in a file, for tests --------------------------------------------


def append(path, events):
    """Add events to the stream in a file; it must have been made (setup)."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"no stream at {path}")
    with open(path, "a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        stream.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in events)


def read_file(path, app):
    try:
        with open(path) as stream:
            events = [json.loads(line) for line in stream if line.strip()]
    except OSError as error:
        raise ConnectionError(f"can't read the stream at {path} ({error})") from error
    return [e for e in events if app is None or e["app"] == app]


def setup_file(path):
    if os.path.exists(path):
        return False
    try:
        open(path, "x").close()
    except OSError as error:
        raise ConnectionError(f"can't make the stream at {path} ({error})") from error
    return True


def user():
    try:
        return getpass.getuser()
    except Exception:
        return str(os.getuid())


# --- Reading the stream ----------------------------------------------------------


async def connect(broker):
    import nats

    errors = []

    async def quietly(error):  # nats-py prints every failed attempt otherwise
        errors.append(error)

    try:  # nats-py keeps trying the first connection: give up after TIMEOUT
        return await asyncio.wait_for(nats.connect(
            broker.nats, user=broker.user, password=broker.password(), connect_timeout=TIMEOUT,
            allow_reconnect=False, max_reconnect_attempts=0, error_cb=quietly), TIMEOUT)
    except (asyncio.TimeoutError, OSError) as error:
        cause = errors[-1] if errors else error
        raise ConnectionError(f"can't reach NATS at {broker.nats} ({cause})") from None


def parsed(time):
    return datetime.datetime.fromisoformat(time)


def read(app=None, since=None, environ=None):
    """Replay the stream: the events (of one app, if given; since a time, if
    given), oldest first. Raises when NATS can't be reached."""
    broker = Broker.from_environ(environ)
    if broker.file:
        events = read_file(broker.file, app)
    else:
        events = asyncio.run(_read(broker, app, since))
    if since is not None:
        events = [e for e in events if parsed(e["time"]) >= since]
    return sorted(events, key=lambda e: parsed(e["time"]))


async def _read(broker, app, since):
    from nats.js.api import AckPolicy, ConsumerConfig, DeliverPolicy

    client = await connect(broker)
    try:
        jetstream = client.jetstream()
        wanted = f"rotation-fm.{app}.>" if app else SUBJECTS
        config = ConsumerConfig(ack_policy=AckPolicy.NONE, filter_subject=wanted, deliver_policy=DeliverPolicy.ALL)
        if since is not None:  # when stored, never before it happened
            config.deliver_policy = DeliverPolicy.BY_START_TIME
            config.opt_start_time = since.astimezone(datetime.timezone.utc).isoformat()
        subscription = await jetstream.pull_subscribe(wanted, stream=STREAM, config=config)
        remaining = (await subscription.consumer_info()).num_pending
        events = []
        while remaining > 0:
            messages = await subscription.fetch(min(remaining, 500), timeout=TIMEOUT)
            events += [json.loads(m.data) for m in messages]
            remaining -= len(messages)
        await subscription.unsubscribe()
        return events
    finally:
        await client.close()


def setup(environ=None, wait=0):
    """Make the stream, if it's not there yet; for up to wait seconds, try
    again while NATS doesn't answer. Return whether it was made."""
    import time

    deadline = time.monotonic() + wait
    while True:
        try:
            broker = Broker.from_environ(environ)
            if broker.file:
                return setup_file(broker.file)
            return asyncio.run(_setup(broker))
        except ConnectionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(2)


async def _setup(broker):
    from nats.js.api import RetentionPolicy, StorageType, StreamConfig
    from nats.js.errors import NotFoundError

    client = await connect(broker)
    try:
        jetstream = client.jetstream()
        try:
            await jetstream.stream_info(STREAM)
            return False
        except NotFoundError:
            await jetstream.add_stream(StreamConfig(
                name=STREAM, subjects=[SUBJECTS], storage=StorageType.FILE,
                retention=RetentionPolicy.LIMITS, description="Rotation FM: everything that happened"))
            return True
    finally:
        await client.close()


# --- Moving from the databases ---------------------------------------------------


def from_database(app, path):
    """The events in a database of before the stream: an application's own
    events.sqlite, or the listening history's database."""
    import sqlite3

    database = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    database.row_factory = sqlite3.Row
    try:
        columns = {row[1] for row in database.execute("PRAGMA table_info(events)")}
        if not columns:
            raise ValueError(f"{path} holds no events")
        rows = [dict(row) for row in database.execute("SELECT * FROM events ORDER BY time, id")]
    finally:
        database.close()
    events = []
    for row in rows:
        moment = parsed(row["time"].replace("Z", "+00:00"))
        if "kind" in columns:  # an application's own
            event = {"time": utc_time(moment), "utc_offset": row["utc_offset"], "app": app,
                     "kind": row["kind"], "result": row["result"], "who": row["who"],
                     "who_name": row["who_name"], "via": row["via"], "details": json.loads(row["details"])}
        else:  # the listening history
            details = {k: row[k] for k in ("file", "musicbrainz_trackid", "listened", "duration")}
            details.update(json.loads(row.get("details") or "{}"))
            event = {"time": utc_time(moment), "utc_offset": row.get("utc_offset"), "app": app,
                     "kind": row["type"], "result": "done", "who": "mpd", "who_name": None, "via": "mpd",
                     "details": details}
        events.append(event)
    return events


def key(event):
    return (event["app"], event["time"], event["kind"], json.dumps(event["details"], sort_keys=True))


def import_database(app, path, environ=None):
    """Publish a database's events into the stream, skipping those already
    there. Return (imported, skipped)."""
    events = from_database(app, path)
    known = {key(e) for e in read(app=app, environ=environ)}
    new = [e for e in events if key(e) not in known]
    broker = Broker.from_environ(environ)
    if broker.file:
        append(broker.file, new)
    else:
        asyncio.run(_publish(broker, new))
    return len(new), len(events) - len(new)


async def _publish(broker, events):
    client = await connect(broker)
    try:
        jetstream = client.jetstream()
        for event in events:
            await jetstream.publish(subject(event), json.dumps(event, ensure_ascii=False).encode(), stream=STREAM)
    finally:
        await client.close()


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(prog="rotation-fm-events", description="Rotation FM's event stream.")
    commands = parser.add_subparsers(dest="command", required=True)
    making = commands.add_parser("setup", help="make the stream, if it's not there yet")
    making.add_argument("--wait", type=float, default=0, metavar="SECONDS",
                        help="how long to keep trying while NATS doesn't answer")
    importing = commands.add_parser("import", help="import a database of before the stream")
    importing.add_argument("app", help="whose events: listening-tracker, dj, telegram-bot, librarian, curator")
    importing.add_argument("database")
    args = parser.parse_args(argv)
    try:
        if args.command == "setup":
            print("made the stream" if setup(wait=args.wait) else "the stream is there")
        else:
            imported, skipped = import_database(args.app, args.database)
            print(f"{args.app}: imported {imported} events" + (f", {skipped} already there" if skipped else ""))
    except Exception as error:
        sys.exit(f"rotation-fm-events: {error.__class__.__name__ if not str(error) else error}")
    return 0

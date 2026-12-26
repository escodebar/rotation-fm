"""The whole of Rotation FM, started fresh for each scenario.

Real MPD (silent output), NATS (the event stream), listening tracker,
beets, curator and dj; the Telegram bot against a stand-in Telegram server.
Tracks really play, so the tracker counts real listening time; they are
short to keep the scenarios quick.
"""

import json
import os
import socket
import struct
import subprocess
import threading
import time
import zlib
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import mpd

from oldaq.music import events as stream

TRACKS_PER_ALBUM = 3
# When playback starts, MPD fills its output ahead, so the first track seems
# to end about 0.2 s early. The tracker allows a tenth of a short track's
# length for that: tracks of 4 s get 0.4 s.
TRACK_SECONDS = 4
TIMEOUT = 20


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(condition, what, timeout=TIMEOUT):
    deadline = time.monotonic() + timeout
    while not (result := condition()):
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.05)
    return result


class System:
    def __init__(self, root: Path):
        self.root = root
        self.music = root / "music"
        self.playlists = root / "playlists"
        for folder in (self.music, self.playlists, root / "home", root / "beets"):
            folder.mkdir(parents=True)
        self.mpd_port = free_port()
        self.nats_port, self.mqtt_port = free_port(), free_port()
        self.env = {
            **os.environ,
            "HOME": str(root / "home"),
            "MPD_HOST": "127.0.0.1",
            "MPD_PORT": str(self.mpd_port),
            "PLAYLISTS_DIR": str(self.playlists),
            "ROTATION_FM_NATS": f"nats://127.0.0.1:{self.nats_port}",
            "ROTATION_FM_MQTT": f"mqtt://127.0.0.1:{self.mqtt_port}",
            "BEETSDIR": str(root / "beets"),
            "LIBRARIAN_STATE": str(root / "librarian"),
            "LIBRARIAN_INCOMING": str(root / "incoming"),
        }
        self.incoming = root / "incoming"
        self.incoming.mkdir()
        # No metadata source: every new album is one beets can't place.
        (root / "beets" / "config.yaml").write_text(
            f"directory: {self.music}\nlibrary: {root / 'library.db'}\n"
            f"plugins: [mpdupdate]\nmpd: {{host: 127.0.0.1, port: {self.mpd_port}}}\n"
        )
        self.processes = []
        self.albums = {}  # title -> track paths relative to the music folder, in order
        self.output = ""  # what the last command printed
        self.history_offset = timedelta()  # keeps earlier listens from overlapping
        self.telegram = None

    # --- Processes --------------------------------------------------------------

    def spawn(self, name, *command, env=None):
        log = (self.root / f"{name}.log").open("w")
        process = subprocess.Popen(command, env=env or self.env, stdout=log, stderr=subprocess.STDOUT)
        self.processes.append((name, process))
        return process

    def log(self, name):
        return (self.root / f"{name}.log").read_text()

    def start(self):
        config = self.root / "mpd.conf"
        config.write_text(f"""
music_directory "{self.music}"
playlist_directory "{self.playlists}"
db_file "{self.root / 'mpd.db'}"
bind_to_address "127.0.0.1"
port "{self.mpd_port}"
zeroconf_enabled "no"
audio_output {{
  type "null"
  name "silence"
  mixer_type "software"
}}
""")
        self.spawn("mpd", "mpd", "--no-daemon", "--stderr", str(config))
        (self.root / "nats.conf").write_text(json.dumps({
            "server_name": "rotation-fm", "host": "127.0.0.1", "port": self.nats_port,
            "jetstream": {"store_dir": str(self.root / "jetstream")},
            "mqtt": {"host": "127.0.0.1", "port": self.mqtt_port}}))
        self.spawn("nats", "nats-server", "-c", str(self.root / "nats.conf"))
        wait_for(lambda: self.reachable(self.mpd_port), "MPD")
        wait_for(lambda: self.reachable(self.nats_port) and self.reachable(self.mqtt_port), "NATS")
        setup = subprocess.run(["rotation-fm-events", "setup"], env=self.env, capture_output=True, text=True)
        assert setup.returncode == 0, setup.stderr
        self.spawn("listening-tracker", "listening-tracker")
        wait_for(lambda: "connected to MPD" in self.log("listening-tracker"), "the tracker")

    def stop(self):
        for _, process in reversed(self.processes):
            process.terminate()
        for _, process in self.processes:
            process.wait(10)
        if self.telegram:
            self.telegram.close()

    @staticmethod
    def reachable(port):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return True
        except OSError:
            return False

    def run(self, *command):
        result = subprocess.run(command, env=self.env, capture_output=True, text=True, timeout=60)
        lines = [l for l in (result.stdout + result.stderr).splitlines() if "deprecated" not in l]
        self.output = "\n".join(lines).strip()
        return result

    # --- The library ------------------------------------------------------------

    def damage(self, folder, track):
        """Overwrite the end of a track with noise, where its last audio is:
        it no longer plays to the end, but beets still reads its tags."""
        path = folder / f"{track:02} Track {track}.flac"
        data = bytearray(path.read_bytes())
        data[-48:-16] = os.urandom(32)
        path.write_bytes(bytes(data))

    def folder_of(self, album):
        return self.music / Path(self.albums[album][0]).parent

    def give_cover(self, album, image):
        """Put a cover image in the album's folder, where MPD looks for one."""
        folder = self.music / Path(self.albums[album][0]).parent
        (folder / "cover.png").write_bytes(image)

    def add_album(self, artist, album, into=None):
        """Make an album of silent tracks, in the music folder or another one."""
        folder = (into or self.music) / artist / album
        folder.mkdir(parents=True)
        silence = bytes(2 * 8000 * TRACK_SECONDS)  # 16-bit mono at 8 kHz
        tracks = []
        for n in range(1, TRACKS_PER_ALBUM + 1):
            path = folder / f"{n:02} Track {n}.flac"
            subprocess.run(
                ["flac", "--silent", "--force-raw-format", "--endian=little", "--sign=signed",
                 "--channels=1", "--bps=16", "--sample-rate=8000",
                 f"--tag=ARTIST={artist}", f"--tag=ALBUMARTIST={artist}", f"--tag=ALBUM={album}",
                 f"--tag=TITLE=Track {n}", f"--tag=TRACKNUMBER={n}", "-o", str(path), "-"],
                input=silence, check=True,
            )
            tracks.append(str(path.relative_to(into or self.music)))
        if into is None:
            self.albums[album] = tracks

    def import_library(self):
        """beets takes the albums as they are tagged; MPD rescans."""
        result = self.run("beet", "import", "-q", "-A", "-C", str(self.music))
        assert result.returncode == 0, self.output
        self.mpd("update")
        wait_for(lambda: "updating_db" not in self.mpd("status"), "MPD's rescan")

    # --- MPD ------------------------------------------------------------------

    def mpd(self, command, *args):
        """Run an MPD command on a connection of its own, closed afterwards:
        checks run many times a second, and MPD takes 100 connections at most."""
        client = mpd.MPDClient()
        client.connect("127.0.0.1", self.mpd_port)
        try:
            if command == "current":  # two commands, one moment
                return client.status()["state"], client.currentsong()
            return getattr(client, command)(*args)
        finally:
            client.disconnect()

    def state(self):
        return self.mpd("status")["state"]

    def current(self):
        """(album, track number) playing, or None."""
        state, song = self.mpd("current")
        if state != "play":
            return None
        return song.get("album"), int(song.get("track", "0"))

    def queued_albums(self):
        albums = []
        for song in self.mpd("playlistinfo"):
            if not albums or albums[-1] != song["album"]:
                albums.append(song["album"])
        return albums

    def wait_until_playing(self, album, track=None):
        try:
            wait_for(lambda: (c := self.current()) and c[0] == album and (track is None or c[1] == track),
                     f"{album} track {track or 1} to play")
        except AssertionError as error:
            raise AssertionError(f"{error}; MPD is at {self.state()}, {self.current()}, "
                                 f"its queue holds {self.queued_albums()}") from None

    def wait_until_stopped(self):
        wait_for(lambda: self.state() == "stop", "the music to stop", timeout=TIMEOUT + 2 * TRACK_SECONDS * 4)

    # --- The event stream ---------------------------------------------------------

    def recorded(self, app):
        """An application's events, as published."""
        return stream.read(app=app, environ=self.env)

    def events(self):
        """What the tracker published: each kind as type, beside its details."""
        return [{**e["details"], "type": e["kind"], "time": e["time"]} for e in self.recorded("listening-tracker")]

    def post_event(self, event):
        """Publish a track event as the tracker would have, at its time."""
        event = dict(event)
        kind, moment = event.pop("type"), datetime.fromisoformat(event.pop("time"))
        tracker = stream.Events("listening-tracker",
                                environ={**self.env, "LISTENING_TRACKER_STATE": str(self.root / "past")})
        tracker.record(kind, actor=("mpd", None, "mpd"), at=moment, **event)

    def settle(self):
        """Wait until the tracker has recorded the end of the last track."""
        wait_for(lambda: (events := self.events()) and events[-1]["type"] != "start",
                 "the tracker to record the last track")

    def heard_before(self, album, times, days_ago):
        start = datetime.now(timezone.utc) - timedelta(days=days_ago) + self.history_offset
        self.history_offset += timedelta(hours=times + 1)
        for n in range(times):
            clock = start + timedelta(hours=n)
            for track in self.albums[album]:
                self.post_event({"type": "start", "file": track, "time": clock.isoformat()})
                clock += timedelta(seconds=TRACK_SECONDS)
                self.post_event({"type": "finish", "file": track, "time": clock.isoformat(),
                                 "listened": TRACK_SECONDS, "duration": TRACK_SECONDS})

    def heard_track_before(self, album, track, days_ago):
        """Heard one track of the album to its end, and nothing else of it."""
        clock = datetime.now(timezone.utc) - timedelta(days=days_ago) + self.history_offset
        self.history_offset += timedelta(hours=1)
        file = self.albums[album][track - 1]
        self.post_event({"type": "start", "file": file, "time": clock.isoformat()})
        clock += timedelta(seconds=TRACK_SECONDS)
        self.post_event({"type": "finish", "file": file, "time": clock.isoformat(),
                         "listened": TRACK_SECONDS, "duration": TRACK_SECONDS})

    def skipped_before(self, album, times, days_ago):
        """Started the album, then chose another one: a skip, each time. The
        other one is heard to its end, so it isn't skipped in turn."""
        start = datetime.now(timezone.utc) - timedelta(days=days_ago) + self.history_offset
        self.history_offset += timedelta(hours=times + 1)
        other = next(a for a in self.albums if a != album)
        for n in range(times):
            clock = start + timedelta(hours=n)
            first = self.albums[album][0]
            self.post_event({"type": "start", "file": first, "time": clock.isoformat()})
            clock += timedelta(seconds=1)
            self.post_event({"type": "interrupt", "file": first, "time": clock.isoformat(),
                             "listened": 1, "duration": TRACK_SECONDS})
            for track in self.albums[other]:
                self.post_event({"type": "start", "file": track, "time": clock.isoformat()})
                clock += timedelta(seconds=TRACK_SECONDS)
                self.post_event({"type": "finish", "file": track, "time": clock.isoformat(),
                                 "listened": TRACK_SECONDS, "duration": TRACK_SECONDS})

    # --- Playlists --------------------------------------------------------------

    def playlist(self, name):
        """The albums of a freshly generated playlist, in order."""
        result = self.run("curator", name)
        assert result.returncode == 0, self.output
        path = self.playlists / f"{name}.m3u"
        albums = []
        for line in path.read_text().splitlines()[1:]:
            album = Path(line).parent.name
            if not albums or albums[-1] != album:
                albums.append(album)
        return albums


def png(red, green, blue, size=8):
    """A real PNG of one color: covers that tell albums apart."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + bytes([red, green, blue]) * size for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


class FakeTelegram:
    """Stands in for api.telegram.org: hands the bot messages and button
    presses, and keeps the messages it sends and edits."""

    BOT = {"id": 42, "is_bot": True, "first_name": "Rotation FM", "username": "rotation_fm_bot"}

    def __init__(self):
        self.updates = []
        self.messages = {}  # message id -> {"chat", "text" (or caption), "photo", "buttons", "offered"}
        self.photos = {}  # file id -> the image's bytes
        self.next_id = 1
        self.lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                method = self.path.rsplit("/", 1)[-1]
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                params = fake.parse(self.headers.get("Content-Type", ""), body)
                reply = json.dumps({"ok": True, "result": fake.answer(method, params)}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def parse(self, content_type, body):
        """Bots send JSON, form fields whose values may be JSON, or files as
        multipart forms: a file becomes the id the fake gives it."""
        if not body:
            return {}
        if "json" in content_type:
            return json.loads(body)
        if "multipart" in content_type:
            form = BytesParser(policy=policy.default).parsebytes(f"Content-Type: {content_type}\r\n\r\n".encode() + body)
            params, files = {}, {}
            for part in form.iter_parts():
                field, value = part.get_param("name", header="content-disposition"), part.get_payload(decode=True)
                if part.get_filename():
                    files[field] = self.store(value)
                else:
                    params[field] = value.decode()
            for key, value in list(params.items()):
                try:
                    params[key] = json.loads(value)
                except ValueError:
                    pass
            params.update(files)
            media = params.get("media")
            if isinstance(media, dict) and str(media.get("media", "")).startswith("attach://"):
                media["media"] = files[media["media"][len("attach://"):]]
            return params
        params = {}
        for key, values in parse_qs(body.decode()).items():
            try:
                params[key] = json.loads(values[-1])
            except ValueError:
                params[key] = values[-1]
        return params

    def store(self, image):
        file_id = "photo-" + sha256(image).hexdigest()[:16]
        self.photos[file_id] = image
        return file_id

    def take_id(self):
        with self.lock:
            self.next_id += 1
            return self.next_id

    def message_object(self, message_id):
        message = self.messages[message_id]
        result = {"message_id": message_id, "date": int(time.time()), "from": self.BOT,
                  "chat": {"id": message["chat"], "type": "private"}}
        if message.get("photo"):
            result["caption"] = message["text"]
            result["photo"] = [{"file_id": message["photo"], "file_unique_id": message["photo"],
                                "width": 320, "height": 320}]
        else:
            result["text"] = message["text"]
        if message["buttons"]:
            result["reply_markup"] = {"inline_keyboard": message["buttons"]}
        return result

    def answer(self, method, params):
        if method == "getMe":
            return self.BOT
        if method == "getUpdates":
            time.sleep(0.2)  # instead of holding the request for up to 50 seconds
            offset = int(params.get("offset") or 0)
            with self.lock:
                return [u for u in self.updates if u["update_id"] >= offset]
        if method in ("sendMessage", "sendPhoto"):
            buttons = (params.get("reply_markup") or {}).get("inline_keyboard", [])
            message_id = self.take_id()
            with self.lock:
                self.messages[message_id] = {
                    "chat": int(params["chat_id"]), "text": params.get("text", params.get("caption", "")),
                    "photo": params.get("photo"), "buttons": buttons, "offered": buttons}
            return self.message_object(message_id)
        if method in ("editMessageText", "editMessageReplyMarkup", "editMessageCaption", "editMessageMedia"):
            message_id = int(params["message_id"])
            with self.lock:
                message = self.messages[message_id]
                if method == "editMessageText":
                    message["text"] = params["text"]
                if method == "editMessageCaption":
                    message["text"] = params.get("caption", "")
                if method == "editMessageMedia":
                    message["photo"] = params["media"]["media"]
                    message["text"] = params["media"].get("caption", "")
                buttons = (params.get("reply_markup") or {}).get("inline_keyboard", [])
                message["buttons"] = buttons
                message["offered"] = message["offered"] + buttons
            return self.message_object(message_id)
        if method == "deleteMessage":
            with self.lock:
                self.messages.pop(int(params["message_id"]), None)
            return True
        return True  # setMyCommands, answerCallbackQuery, deleteWebhook, ...

    def user(self, user):
        return {"id": user, "is_bot": False, "first_name": f"User {user}"}

    def message(self, user, text):
        update_id = self.take_id()
        message = {"message_id": update_id, "date": int(time.time()), "from": self.user(user),
                   "chat": {"id": user, "type": "private"}, "text": text}
        if text.startswith("/"):
            message["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
        with self.lock:
            self.updates.append({"update_id": update_id, "message": message})

    def press(self, user, label, message_id=None):
        """Press a button the bot offers, once it does: on the given message,
        or the latest one."""
        return wait_for(lambda: self.try_press(user, label, message_id),
                        f"a {label!r} button; the bot sent {self.texts(user)}")

    def press_data(self, user, data, message_id):
        """Press the button with this data: for buttons that look alike."""
        message = self.messages[message_id]
        wait_for(lambda: any(b["callback_data"] == data for row in message["buttons"] for b in row),
                 f"a button {data!r}")
        update_id = self.take_id()
        with self.lock:
            self.updates.append({"update_id": update_id, "callback_query": {
                "id": str(update_id), "from": self.user(user), "chat_instance": "1",
                "data": data, "message": self.message_object(message_id)}})

    def try_press(self, user, label, message_id):
        with self.lock:
            candidates = [message_id] if message_id else sorted(self.messages, reverse=True)
            # The buttons a message shows now; then ones it showed before an edit.
            found = [(candidate, button["callback_data"])
                     for shown in ("buttons", "offered") for candidate in candidates
                     for row in self.messages[candidate][shown] for button in row
                     if self.messages[candidate]["chat"] == user and button["text"] == label]
            if not found:
                return None
            candidate, data = found[0]
        update_id = self.take_id()
        with self.lock:
            self.updates.append({"update_id": update_id, "callback_query": {
                "id": str(update_id), "from": self.user(user), "chat_instance": "1",
                "data": data, "message": self.message_object(candidate)}})
        return candidate

    def texts(self, user):
        with self.lock:
            return [m["text"] for m in self.messages.values() if m["chat"] == user]

    def wait_for_reply(self, user, text):
        wait_for(lambda: text in self.texts(user), f"the bot to answer {text!r}; it sent {self.texts(user)}")

    def wait_for_message_starting(self, user, start):
        def found():
            with self.lock:
                return next((i for i, m in self.messages.items()
                             if m["chat"] == user and m["text"].startswith(start)), None)
        return wait_for(found, f"a message starting {start!r}; the bot sent {self.texts(user)}")

    def newest(self):
        """The id of the newest message so far, for waiting for a newer one."""
        with self.lock:
            return max(self.messages, default=0)

    def wait_for_message_with_button(self, user, label, after=0):
        """The newest message with this button; only one newer than `after`."""
        def found():
            with self.lock:
                return next((i for i, m in sorted(self.messages.items(), reverse=True) if m["chat"] == user
                             and i > after and any(b["text"] == label for row in m["buttons"] for b in row)), None)
        return wait_for(found, f"a message with a {label!r} button; the bot sent {self.texts(user)}")

    def close(self):
        self.server.shutdown()
        self.server.server_close()

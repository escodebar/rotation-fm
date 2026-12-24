"""The whole of Rotation FM, started fresh for each scenario.

Real MPD (silent output), listening history, listening tracker, beets,
smart-playlists and dj; the Telegram bot against a stand-in Telegram server.
Tracks really play, so the tracker counts real listening time; they are
short to keep the scenarios quick.
"""

import json
import os
import socket
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen

import mpd

TRACKS_PER_ALBUM = 2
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
        self.history_url = f"http://127.0.0.1:{free_port()}"
        self.env = {
            **os.environ,
            "HOME": str(root / "home"),
            "MPD_HOST": "127.0.0.1",
            "MPD_PORT": str(self.mpd_port),
            "PLAYLISTS_DIR": str(self.playlists),
            "LISTENING_HISTORY_URL": self.history_url,
            "LISTENING_HISTORY_DB": str(root / "history.db"),
            "BEETSDIR": str(root / "beets"),
            "MUSIC_LIBRARY_STATE": str(root / "music-library"),
        }
        (root / "beets" / "config.yaml").write_text(
            f"directory: {self.music}\nlibrary: {root / 'library.db'}\nplugins: []\n"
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
}}
""")
        self.spawn("mpd", "mpd", "--no-daemon", "--stderr", str(config))
        self.spawn("listening-history", "listening-history")
        wait_for(lambda: self.reachable(self.mpd_port), "MPD")
        wait_for(lambda: self.reachable(int(self.history_url.rsplit(":", 1)[1])), "the listening history")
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

    def add_album(self, artist, album):
        folder = self.music / artist / album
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
            tracks.append(str(path.relative_to(self.music)))
        self.albums[album] = tracks

    def import_library(self):
        """beets takes the albums as they are tagged; MPD rescans."""
        result = self.run("beet", "import", "-q", "-A", "-C", str(self.music))
        assert result.returncode == 0, self.output
        client = self.mpd()
        client.update()
        wait_for(lambda: "updating_db" not in client.status(), "MPD's rescan")

    # --- MPD ------------------------------------------------------------------

    def mpd(self):
        client = mpd.MPDClient()
        client.connect("127.0.0.1", self.mpd_port)
        return client

    def state(self):
        return self.mpd().status()["state"]

    def current(self):
        """(album, track number) playing, or None."""
        client = self.mpd()
        if client.status()["state"] != "play":
            return None
        song = client.currentsong()
        return song.get("album"), int(song.get("track", "0"))

    def queued_albums(self):
        albums = []
        for song in self.mpd().playlistinfo():
            if not albums or albums[-1] != song["album"]:
                albums.append(song["album"])
        return albums

    def wait_until_playing(self, album, track=None):
        wait_for(lambda: (c := self.current()) and c[0] == album and (track is None or c[1] == track),
                 f"{album} track {track or 1} to play")

    def wait_until_stopped(self):
        wait_for(lambda: self.state() == "stop", "the music to stop", timeout=TIMEOUT + 2 * TRACK_SECONDS * 4)

    # --- The listening history ----------------------------------------------------

    def events(self):
        with urlopen(self.history_url + "/events") as response:
            return json.load(response)

    def post_event(self, event):
        request = Request(self.history_url + "/events", data=json.dumps(event).encode(),
                          headers={"Content-Type": "application/json"})
        urlopen(request).close()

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

    # --- Playlists --------------------------------------------------------------

    def playlist(self, name):
        """The albums of a freshly generated playlist, in order."""
        result = self.run("smart-playlists", name)
        assert result.returncode == 0, self.output
        path = self.playlists / f"{name}.m3u"
        albums = []
        for line in path.read_text().splitlines()[1:]:
            album = Path(line).parent.name
            if not albums or albums[-1] != album:
                albums.append(album)
        return albums


class FakeTelegram:
    """Stands in for api.telegram.org: hands the bot messages, records its replies."""

    def __init__(self):
        self.updates, self.sent = [], []
        self.next_update = 1
        self.lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                method = self.path.rsplit("/", 1)[-1]
                params = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                body = json.dumps({"ok": True, "result": fake.answer(method, params)}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def answer(self, method, params):
        if method == "getUpdates":
            time.sleep(0.2)  # instead of holding the request for up to 50 seconds
            with self.lock:
                offset = params.get("offset") or 0
                return [u for u in self.updates if u["update_id"] >= offset]
        if method == "sendMessage":
            with self.lock:
                self.sent.append((params["chat_id"], params["text"]))
            return {"message_id": len(self.sent), "chat": {"id": params["chat_id"]}}
        return True

    def message(self, user, text):
        with self.lock:
            self.updates.append({"update_id": self.next_update, "message": {
                "message_id": self.next_update, "from": {"id": user, "username": f"user{user}"},
                "chat": {"id": user}, "text": text}})
            self.next_update += 1

    def wait_for_reply(self, user, text):
        wait_for(lambda: (user, text) in self.sent, f"the bot to answer {text!r}; it sent {self.sent}")

    def close(self):
        self.server.shutdown()
        self.server.server_close()

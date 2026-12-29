"""A fake MPD: enough of MPD's protocol and behavior for dj's tests.

It reads the library from the FLAC files in a folder (their tags and
lengths), keeps a queue, plays it in real time (a track ends after its
length), and tells idle clients what changed. It plays nothing: no sound,
no decoding.

It stands in for MPD as dj sees it, so it must behave the same. With
ROTATION_FM_TESTS=real the same tests run against a real MPD: when one
passes here and fails there, this is out of date. Update it to match.
"""

import re
import select
import socket
import struct
import threading
import time
from pathlib import Path

VERSION = "0.24.0"
CHUNK = 8192  # binary responses (covers) come in pieces of at most this size

# Vorbis comments, as MPD names them
TAGS = {"ARTIST": "Artist", "ALBUMARTIST": "AlbumArtist", "ALBUM": "Album", "TITLE": "Title",
        "TRACKNUMBER": "Track", "DISCNUMBER": "Disc", "DATE": "Date",
        "MUSICBRAINZ_ALBUMID": "MUSICBRAINZ_ALBUMID", "MUSICBRAINZ_TRACKID": "MUSICBRAINZ_TRACKID"}


class Ack(Exception):
    """An error MPD reports: ACK [code@0] {command} message."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# --- The library ----------------------------------------------------------------

def read_flac(path):
    """(tags, duration in seconds, embedded picture or None) of a FLAC file."""
    data = Path(path).read_bytes()
    if data[:4] != b"fLaC":
        raise ValueError(f"not a FLAC file: {path}")
    position, tags, duration, picture = 4, {}, 0.0, None
    while position < len(data):
        header = data[position]
        last, kind = header & 0x80, header & 0x7F
        length = int.from_bytes(data[position + 1:position + 4], "big")
        block = data[position + 4:position + 4 + length]
        if kind == 0:  # STREAMINFO: sample rate (20 bits), then total samples (36 bits)
            bits = int.from_bytes(block[10:18], "big")
            rate, samples = bits >> 44, bits & ((1 << 36) - 1)
            duration = samples / rate if rate else 0.0
        elif kind == 4:  # VORBIS_COMMENT, little-endian lengths
            vendor = struct.unpack_from("<I", block, 0)[0]
            offset = 4 + vendor
            count = struct.unpack_from("<I", block, offset)[0]
            offset += 4
            for _ in range(count):
                size = struct.unpack_from("<I", block, offset)[0]
                key, _, value = block[offset + 4:offset + 4 + size].decode().partition("=")
                offset += 4 + size
                if key.upper() in TAGS:
                    tags.setdefault(TAGS[key.upper()], value)
        elif kind == 6:  # PICTURE: type, mime, description, size fields, then the image
            offset = 4
            mime = struct.unpack_from(">I", block, offset)[0]
            offset += 4 + mime
            description = struct.unpack_from(">I", block, offset)[0]
            offset += 4 + description + 16
            size = struct.unpack_from(">I", block, offset)[0]
            picture = block[offset + 4:offset + 4 + size]
        position += 4 + length
        if last:
            break
    return tags, duration, picture


class Song:
    def __init__(self, music, path):
        self.file = path.relative_to(music).as_posix()
        self.path = path
        self.tags, self.duration, self.picture = read_flac(path)

    def fields(self):
        lines = [("file", self.file)] + list(self.tags.items())
        return lines + [("Time", str(round(self.duration))), ("duration", f"{self.duration:.3f}")]


# --- Playback ---------------------------------------------------------------------

class Player:
    """MPD's queue and player, played in real time."""

    def __init__(self, music):
        self.music = Path(music)
        self.songs = {song.file: song for song in
                      (Song(self.music, path) for path in sorted(self.music.rglob("*.flac")))}
        self.queue = []  # (id, Song)
        self.next_id = 1
        self.version = 1
        self.current = None  # position in the queue, also when stopped
        self.state = "stop"
        self.started = 0.0  # when the current track would have started, playing on
        self.paused_at = 0.0  # elapsed seconds, while paused
        self.volume = 100
        self.options = {"random": 0, "single": 0, "consume": 0, "repeat": 0}
        self.lock = threading.Condition()
        self.clients = []  # each client's changed subsystems, for idle

    # Changes, for idle clients
    def changed(self, *subsystems):
        for pending in self.clients:
            pending.update(subsystems)
        self.lock.notify_all()

    def queue_changed(self):
        self.version += 1
        self.changed("playlist")

    # Time
    def elapsed(self):
        if self.state == "play":
            return time.monotonic() - self.started
        if self.state == "pause":
            return self.paused_at
        return 0.0

    def tick(self):
        """Move on past every track that ended since we last looked."""
        moved = False
        while self.state == "play" and self.current is not None:
            song = self.queue[self.current][1]
            ended = self.started + song.duration
            if time.monotonic() < ended:
                break
            if self.current + 1 < len(self.queue):
                self.current += 1
                self.started = ended
            else:  # the end of the queue: MPD stops
                self.state, self.current = "stop", None
            moved = True
        if moved:
            self.changed("player")

    def start(self, position):
        if not 0 <= position < len(self.queue):
            raise Ack(2, "Bad song index")
        self.current, self.state, self.started = position, "play", time.monotonic()
        self.changed("player")

    # The status
    def status(self):
        fields = [("volume", str(self.volume))]
        fields += [(name, str(value)) for name, value in self.options.items()]
        fields += [("playlist", str(self.version)), ("playlistlength", str(len(self.queue))),
                   ("state", self.state)]
        if self.current is not None and self.current < len(self.queue):
            song_id, song = self.queue[self.current]
            fields += [("song", str(self.current)), ("songid", str(song_id))]
            if self.current + 1 < len(self.queue):
                fields += [("nextsong", str(self.current + 1)),
                           ("nextsongid", str(self.queue[self.current + 1][0]))]
            if self.state != "stop":
                fields += [("elapsed", f"{self.elapsed():.3f}"), ("duration", f"{song.duration:.3f}")]
        return fields

    def entry(self, position):
        song_id, song = self.queue[position]
        return song.fields() + [("Pos", str(position)), ("Id", str(song_id))]


class FakeMPD:
    """The server: one thread per client, on 127.0.0.1."""

    def __init__(self, music):
        self.player = Player(music)
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.running = True
        self.connections = []

    def __enter__(self):
        threading.Thread(target=self.accept, daemon=True).start()
        threading.Thread(target=self.clock, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.running = False
        self.server.close()
        for connection in self.connections:  # its clients' threads end
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def clock(self):
        """Tracks end on their own: idle clients hear of it."""
        while self.running:
            with self.player.lock:
                self.player.tick()
            time.sleep(0.02)

    def accept(self):
        while self.running:
            try:
                connection, _ = self.server.accept()
            except OSError:
                return
            self.connections.append(connection)
            threading.Thread(target=Client(self.player, connection).serve, daemon=True).start()


def arguments(line):
    """A command line split as MPD does: words, or "quoted" with \\ escapes."""
    words = re.findall(r'"((?:[^"\\]|\\.)*)"|(\S+)', line)
    return [re.sub(r"\\(.)", r"\1", quoted) if quoted or not bare else bare for quoted, bare in words]


class Client:
    def __init__(self, player, connection):
        self.player, self.connection = player, connection
        self.buffer = b""
        self.pending = set()

    def readline(self, timeout=None):
        """The next line, without its newline; None if the timeout passed
        first. Raises ConnectionError when the client is gone."""
        deadline = None if timeout is None else time.monotonic() + timeout
        while b"\n" not in self.buffer:
            wait = None if deadline is None else max(0.0, deadline - time.monotonic())
            if not select.select([self.connection], [], [], wait)[0]:
                return None
            data = self.connection.recv(4096)
            if not data:
                raise ConnectionError("gone")
            self.buffer += data
        line, _, self.buffer = self.buffer.partition(b"\n")
        return line

    def send(self, data):
        self.connection.sendall(data if isinstance(data, bytes) else data.encode())

    def serve(self):
        with self.player.lock:
            self.player.clients.append(self.pending)
        try:
            self.send(f"OK MPD {VERSION}\n")
            while True:
                words = arguments(self.readline().decode())
                if not words:
                    continue
                command, args = words[0], words[1:]
                if command == "close":
                    return
                try:
                    if command == "idle":
                        self.idle(args)
                        continue
                    if command == "noidle":
                        self.send("OK\n")
                        continue
                    with self.player.lock:
                        self.player.tick()
                        response = self.run(command, args)
                    self.send(response + b"OK\n" if isinstance(response, bytes) else
                              "".join(f"{k}: {v}\n" for k, v in response) + "OK\n")
                except Ack as error:
                    self.send(f"ACK [{error.code}@0] {{{command}}} {error}\n")
        except (OSError, ConnectionError, ValueError):  # the client, or the fake, is gone
            return
        finally:
            with self.player.lock:
                self.player.clients.remove(self.pending)
            self.connection.close()

    def idle(self, subsystems):
        """Wait until one of the subsystems changes (or the client says noidle)."""
        wanted = set(subsystems) or {"player", "playlist", "mixer", "options", "database"}
        while True:
            with self.player.lock:
                changed = self.pending & wanted
                if changed:
                    self.pending.difference_update(changed)
                    self.send("".join(f"changed: {s}\n" for s in sorted(changed)) + "OK\n")
                    return
                self.player.lock.wait(0.05)
            line = self.readline(timeout=0)  # the client may give up: noidle
            if line is not None and line.strip() == b"noidle":
                self.send("OK\n")
                return

    # --- Commands -------------------------------------------------------------------

    def run(self, command, args):
        player = self.player
        handler = getattr(self, f"do_{command}", None)
        if handler is None:
            raise Ack(5, f'unknown command "{command}"')
        return handler(player, *args)

    def do_ping(self, player):
        return []

    def do_password(self, player, password):
        return []

    def do_status(self, player):
        return player.status()

    def do_stats(self, player):
        albums = {(s.tags.get("AlbumArtist") or s.tags.get("Artist"), s.tags.get("Album"))
                  for s in player.songs.values()}
        artists = {s.tags.get("Artist") for s in player.songs.values()}
        return [("artists", str(len(artists))), ("albums", str(len(albums))),
                ("songs", str(len(player.songs))), ("uptime", "1"), ("playtime", "0"),
                ("db_playtime", str(round(sum(s.duration for s in player.songs.values())))),
                ("db_update", "0")]

    def do_currentsong(self, player):
        if player.current is None or player.current >= len(player.queue):
            return []
        return player.entry(player.current)

    def do_playlistinfo(self, player, *position):
        if position:
            return player.entry(int(position[0]))
        return [field for n in range(len(player.queue)) for field in player.entry(n)]

    def do_listallinfo(self, player, *path):
        return [field for song in player.songs.values() for field in song.fields()]

    def matching(self, args, exact):
        if len(args) % 2:
            raise Ack(2, "Not enough arguments")
        found = []
        for song in player_songs(self.player):
            ok = True
            for tag, value in zip(args[::2], args[1::2]):
                have = song.file if tag.lower() == "file" else next(
                    (v for k, v in song.tags.items() if k.lower() == tag.lower()), "")
                ok &= have == value if exact else value.lower() in have.lower()
            if ok:
                found.append(song)
        return found

    def do_search(self, player, *args):
        return [field for song in self.matching(args, exact=False) for field in song.fields()]

    def do_find(self, player, *args):
        return [field for song in self.matching(args, exact=True) for field in song.fields()]

    def do_findadd(self, player, *args):
        for song in self.matching(args, exact=True):
            self.add(song.file)
        return []

    def add(self, file, position=None):
        player = self.player
        song = player.songs.get(file)
        if song is None:
            raise Ack(50, "No such song")
        position = len(player.queue) if position is None else int(position)
        if not 0 <= position <= len(player.queue):
            raise Ack(2, "Bad song index")
        song_id = player.next_id
        player.next_id += 1
        player.queue.insert(position, (song_id, song))
        if player.current is not None and position <= player.current:
            player.current += 1
        player.queue_changed()
        return song_id

    def do_add(self, player, file, *position):
        self.add(file, *position)
        return []

    def do_addid(self, player, file, *position):
        return [("Id", str(self.add(file, *position)))]

    def do_clear(self, player):
        player.queue, player.current, player.state = [], None, "stop"
        player.queue_changed()
        player.changed("player")
        return []

    def do_play(self, player, *position):
        if position:
            player.start(int(position[0]))
        elif player.state == "pause":
            self.do_pause(player, "0")
        elif player.state == "stop":
            player.start(player.current or 0)
        return []

    def do_stop(self, player):
        if player.state != "stop":
            player.state = "stop"
            player.changed("player")
        return []

    def do_pause(self, player, *on):
        pause = player.state == "play" if not on else on[0] == "1"
        if pause and player.state == "play":
            player.paused_at, player.state = player.elapsed(), "pause"
            player.changed("player")
        elif not pause and player.state == "pause":
            player.started, player.state = time.monotonic() - player.paused_at, "play"
            player.changed("player")
        return []

    def do_next(self, player):
        if player.state == "stop" or player.current is None:
            return []
        if player.current + 1 < len(player.queue):
            state = player.state
            player.start(player.current + 1)
            if state == "pause":
                player.paused_at, player.state = 0.0, "pause"
        else:
            player.state, player.current = "stop", None
            player.changed("player")
        return []

    def option(self, name, value):
        self.player.options[name] = int(value)
        self.player.changed("options")
        return []

    def do_random(self, player, value):
        return self.option("random", value)

    def do_single(self, player, value):
        return self.option("single", value)

    def do_consume(self, player, value):
        return self.option("consume", value)

    def do_repeat(self, player, value):
        return self.option("repeat", value)

    def do_setvol(self, player, value):
        volume = int(value)
        if not 0 <= volume <= 100:
            raise Ack(2, "Invalid volume value")
        if volume != player.volume:
            player.volume = volume
            player.changed("mixer")
        return []

    def do_getvol(self, player):
        return [("volume", str(player.volume))]

    def binary(self, data, offset, extra=()):
        offset = int(offset)
        piece = data[offset:offset + CHUNK]
        head = [("size", str(len(data))), *extra, ("binary", str(len(piece)))]
        return "".join(f"{k}: {v}\n" for k, v in head).encode() + piece + b"\n"

    def do_albumart(self, player, file, offset="0"):
        song = player.songs.get(file)
        if song is None:
            raise Ack(50, "No such file")
        for name in ("cover.png", "cover.jpg", "cover.jpeg", "folder.jpg"):
            image = song.path.parent / name
            if image.exists():
                return self.binary(image.read_bytes(), offset)
        raise Ack(50, "No file exists")

    def do_readpicture(self, player, file, offset="0"):
        song = player.songs.get(file)
        if song is None:
            raise Ack(50, "No such file")
        if song.picture is None:
            return []
        return self.binary(song.picture, offset, extra=[("type", "image/png")])


def player_songs(player):
    return player.songs.values()

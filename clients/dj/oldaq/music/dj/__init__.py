"""dj: play the smart playlists album by album through MPD."""

import argparse
import json
import os
import re
import subprocess
import sys

import mpd


def first(value):
    """MPD returns a list for tags with several values."""
    if isinstance(value, list):
        return value[0] if value else ""
    return value or ""


def album_of(song):
    """Identify the album a song belongs to."""
    if mbid := first(song.get("musicbrainz_albumid")):
        return mbid
    return (first(song.get("albumartist")) or first(song.get("artist")), first(song.get("album")))


def artist_of(song):
    return first(song.get("albumartist")) or first(song.get("artist"))


def album_name(song):
    return f"{artist_of(song)} - {first(song.get('album'))}"


def described(song):
    return {"artist": artist_of(song), "album": first(song.get("album"))}


def albums_in(songs):
    """The albums of a list of songs, in order, each with its first song."""
    seen, albums = set(), []
    for song in songs:
        if song.get("file") and album_of(song) not in seen:
            seen.add(album_of(song))
            albums.append(song)
    return albums


def number(value):
    try:
        return int(first(value).split("/")[0])
    except ValueError:
        return 0


def simple(name):
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def connect():
    host = os.environ.get("MPD_HOST", "localhost")
    password = None
    if "@" in host and not host.startswith("@"):
        password, host = host.split("@", 1)
    client = mpd.MPDClient()
    client.connect(host, int(os.environ.get("MPD_PORT", "6600")))
    if password:
        client.password(password)
    return client


def current_album_end(client, state=None):
    """Position right after the current album's last track in the queue, or
    None if nothing is playing (or paused). Pass MPD's state if already asked."""
    if (state or client.status().get("state")) not in ("play", "pause"):
        return None  # stopped: MPD may still point at a song, but nothing plays
    song = client.currentsong()
    if not song:
        return None
    album = album_of(song)
    queue = client.playlistinfo()
    position = int(song["pos"]) + 1
    while position < len(queue) and album_of(queue[position]) == album:
        position += 1
    return position


def generate(client, name, shuffle=False):
    """Regenerate a smart playlist; return its name as MPD knows it."""
    command = ["smart-playlists", name] + (["--shuffle"] if shuffle else [])
    if subprocess.run(command, stdout=subprocess.DEVNULL).returncode != 0:
        sys.exit(1)
    matches = [p["playlist"] for p in client.listplaylists() if simple(p["playlist"]) == simple(name)]
    if not matches:
        sys.exit(f"dj: MPD does not know the playlist {name!r}; is PLAYLISTS_DIR "
                 "MPD's playlist_directory?")
    return matches[0]


def play(client, name, shuffle):
    playlist = generate(client, name, shuffle)
    client.clear()
    client.load(playlist)
    if client.status().get("playlistlength", "0") == "0":
        print(f"{playlist} is empty.")
        return
    client.random(0)  # albums are listened to in order
    client.single(0)
    client.play(0)
    print(f"Playing {playlist}: {album_name(client.currentsong())}")


def show(client, name, as_json=False):
    playlist = generate(client, name)
    albums = [described(song) for song in albums_in(client.listplaylistinfo(playlist))]
    if as_json:
        print(json.dumps({"playlist": playlist, "albums": albums}))
        return
    print(f"{playlist}: {len(albums)} album(s)")
    for n, album in enumerate(albums, 1):
        print(f"{n}. {album['artist']} - {album['album']}")


def albums(client, as_json=False):
    found = sorted((described(song) for song in albums_in(client.listallinfo())),
                   key=lambda a: (a["artist"].lower(), a["album"].lower()))
    for album in found:
        print(json.dumps(album) if as_json else f"{album['artist']} - {album['album']}")


def status(client):
    """What's playing and what comes next, as a dict."""
    state = client.status().get("state", "stop")
    end = current_album_end(client, state)  # the same state: music may start meanwhile
    if end is None:
        return {"state": "stop", "album": None, "next": None}
    queue = client.playlistinfo()
    return {"state": state, "album": described(client.currentsong()),
            "next": described(queue[end]) if end < len(queue) else None}


def status_text(current):
    if current["album"] is None:
        return "Stopped"
    word = "Playing" if current["state"] == "play" else "Paused"
    lines = [f"{word} {current['album']['artist']} - {current['album']['album']}"]
    if current["next"]:
        lines.append(f"Next: {current['next']['artist']} - {current['next']['album']}")
    return "\n".join(lines)


def print_status(client, as_json=False, follow=False):
    last = None
    while True:
        current = status(client)
        if current != last:  # a new track of the same album changes nothing
            print(json.dumps(current) if as_json else status_text(current), flush=True)
            last = current
        if not follow:
            return
        client.idle("player", "playlist")


def cover(client):
    """Write the cover of the album playing: its folder's image, else the
    one embedded in the track."""
    if current_album_end(client) is None:
        sys.exit("dj: nothing is playing")
    song = client.currentsong()
    for command in (client.albumart, client.readpicture):
        try:
            picture = command(song["file"])
        except mpd.CommandError:  # albumart: no image in the folder
            continue
        if picture.get("binary"):
            sys.stdout.buffer.write(picture["binary"])
            return
    sys.exit(f"dj: {album_name(song)} has no cover")


def playlists():
    """The smart playlists, also those never generated (MPD doesn't know them yet)."""
    result = subprocess.run(["smart-playlists", "--list"])
    if result.returncode != 0:
        sys.exit(result.returncode)


def skip(client):
    end = current_album_end(client)
    if end is None:
        sys.exit("dj: nothing is playing")
    if end >= int(client.status()["playlistlength"]):
        client.stop()
        print("That was the last album.")
        return
    client.play(end)
    print(f"Playing {album_name(client.currentsong())}")


def queue(client, name, artist=None, now=False):
    songs = client.search("album", name)
    if artist:
        songs = [s for s in songs if simple(artist_of(s)) == simple(artist)]
    albums = {}
    for song in songs:
        albums.setdefault(album_of(song), []).append(song)
    exact = {k: v for k, v in albums.items() if simple(first(v[0].get("album"))) == simple(name)}
    albums = exact or albums
    if not albums:
        sys.exit(f"dj: no album matches {name!r}")
    if len(albums) > 1:
        names = sorted(album_name(v[0]) for v in albums.values())
        sys.exit(f"dj: {name!r} matches several albums:\n  " + "\n  ".join(names))
    tracks = next(iter(albums.values()))
    tracks.sort(key=lambda s: (number(s.get("disc", "0")), number(s.get("track", "0")), s["file"]))

    end = current_album_end(client)
    if end is None:
        # Nothing plays: what's left in the queue was already played or
        # abandoned, and must not play again after this album.
        client.clear()
    position = 0 if end is None else end
    for offset, track in enumerate(tracks):
        client.addid(track["file"], position + offset)
    if end is None or now:
        client.play(position)
        print(f"Playing {album_name(tracks[0])}")
    else:
        print(f"Up next: {album_name(tracks[0])}")


def library(*args):
    """Hand over to the music-library command (importing music)."""
    return subprocess.run(["music-library", *args]).returncode


def main(argv=None):
    parser = argparse.ArgumentParser(prog="dj", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    play_parser = commands.add_parser("play", help="regenerate a smart playlist and play it")
    play_parser.add_argument("playlist", help="e.g. top-10 or 'Flavor of the Month'")
    play_parser.add_argument("--shuffle", action="store_true", help="shuffle the albums")
    commands.add_parser("skip", help="skip to the next album")
    commands.add_parser("playlists", help="list the playlists MPD knows")
    show_parser = commands.add_parser("show", help="regenerate a smart playlist and list its albums")
    show_parser.add_argument("playlist")
    show_parser.add_argument("--json", action="store_true")
    albums_parser = commands.add_parser("albums", help="list every album in the library")
    albums_parser.add_argument("--json", action="store_true")
    status_parser = commands.add_parser("status", help="what's playing, and what comes next")
    status_parser.add_argument("--json", action="store_true")
    commands.add_parser("cover", help="write the cover of the album playing to the output")
    status_parser.add_argument("--follow", action="store_true", help="print again when the album changes")
    import_parser = commands.add_parser("import", help="look for new music in the incoming folders")
    import_parser.add_argument("--json", action="store_true")
    pending_parser = commands.add_parser("pending", help="list albums waiting for a decision")
    pending_parser.add_argument("--json", action="store_true")
    resolve_parser = commands.add_parser("resolve", help="decide about a pending album")
    resolve_parser.add_argument("id")
    choice = resolve_parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--release", help="import as this suggested release")
    choice.add_argument("--as-is", action="store_true", help="import with the files' own tags")
    choice.add_argument("--skip", action="store_true", help="leave it in the incoming folder")
    queue_parser = commands.add_parser("queue", help="play an album after the current one")
    queue_parser.add_argument("album", help="album title (or part of it)")
    queue_parser.add_argument("--artist", help="only this artist's albums")
    queue_parser.add_argument("--now", action="store_true", help="play it right away")
    args = parser.parse_args(argv)

    if args.command == "import":
        return library("import", *(["--json"] if args.json else []))
    if args.command == "pending":
        return library("pending", *(["--json"] if args.json else []))
    if args.command == "resolve":
        choice = (["--release", args.release] if args.release
                  else ["--as-is"] if args.as_is else ["--skip"])
        return library("resolve", args.id, *choice)

    if args.command == "playlists":
        return playlists()

    client = connect()
    if args.command == "play":
        play(client, args.playlist, args.shuffle)
    elif args.command == "show":
        show(client, args.playlist, args.json)
    elif args.command == "albums":
        albums(client, args.json)
    elif args.command == "cover":
        cover(client)
    elif args.command == "status":
        try:
            print_status(client, args.json, args.follow)
        except KeyboardInterrupt:
            pass
    elif args.command == "skip":
        skip(client)
    else:
        queue(client, args.album, args.artist, args.now)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""dj: play the smart playlists album by album through MPD."""

import argparse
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


def album_name(song):
    artist = first(song.get("albumartist")) or first(song.get("artist"))
    return f"{artist} - {first(song.get('album'))}"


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


def current_album_end(client):
    """Position right after the current album's last track in the queue, or
    None if nothing is playing (or paused)."""
    if client.status().get("state") not in ("play", "pause"):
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


def play(client, name, shuffle):
    command = ["smart-playlists", name] + (["--shuffle"] if shuffle else [])
    if subprocess.run(command, stdout=subprocess.DEVNULL).returncode != 0:
        sys.exit(1)
    matches = [p["playlist"] for p in client.listplaylists() if simple(p["playlist"]) == simple(name)]
    if not matches:
        sys.exit(f"dj: MPD does not know the playlist {name!r}; is PLAYLISTS_DIR "
                 "MPD's playlist_directory?")
    playlist = matches[0]
    client.clear()
    client.load(playlist)
    if client.status().get("playlistlength", "0") == "0":
        print(f"{playlist} is empty.")
        return
    client.random(0)  # albums are listened to in order
    client.single(0)
    client.play(0)
    print(f"Playing {playlist}: {album_name(client.currentsong())}")


def playlists(client):
    for name in sorted(p["playlist"] for p in client.listplaylists()):
        print(name)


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


def queue(client, name):
    songs = client.search("album", name)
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
    if end is None:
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
    args = parser.parse_args(argv)

    if args.command == "import":
        return library("import", *(["--json"] if args.json else []))
    if args.command == "pending":
        return library("pending", *(["--json"] if args.json else []))
    if args.command == "resolve":
        choice = (["--release", args.release] if args.release
                  else ["--as-is"] if args.as_is else ["--skip"])
        return library("resolve", args.id, *choice)

    client = connect()
    if args.command == "play":
        play(client, args.playlist, args.shuffle)
    elif args.command == "playlists":
        playlists(client)
    elif args.command == "skip":
        skip(client)
    else:
        queue(client, args.album)
    return 0


if __name__ == "__main__":
    sys.exit(main())

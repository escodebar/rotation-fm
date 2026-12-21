"""Playlist Generator: builds the smart playlists from the listening history
and the music library, and writes them as m3u files."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import urlopen
import argparse
import json
import os
import random
import re
import sys

MONTH = timedelta(days=30)
SEASON = timedelta(days=90)
YEAR = timedelta(days=365)


# --- Music library (beets) ---------------------------------------------------


@dataclass
class Album:
    id: int
    name: str  # "Album Artist - Album", for display
    added: datetime
    tracks: list  # beets item ids, in album order
    paths: list  # absolute file paths, in album order
    plays: list = field(default_factory=list)  # times of full plays
    skips: list = field(default_factory=list)  # times of skips


def read_library():
    """Return (albums by id, track lookup) from the beets library.

    The lookup maps a MusicBrainz track id or a path relative to the music
    directory (as MPD reports it) to (album id, item id).
    """
    from beets import config
    from beets.library import Library

    config.read()
    directory = Path(config["directory"].as_filename())
    library = Library(config["library"].as_filename(), str(directory))
    albums, lookup = {}, {}
    for album in library.albums():
        items = sorted(album.items(), key=lambda i: (i.disc or 0, i.track or 0))
        paths = [os.fsdecode(item.path) for item in items]
        albums[album.id] = Album(
            id=album.id,
            name=f"{album.albumartist} - {album.album}",
            added=datetime.fromtimestamp(album.added, timezone.utc),
            tracks=[item.id for item in items],
            paths=paths,
        )
        for item, path in zip(items, paths):
            lookup[os.path.relpath(path, directory)] = (album.id, item.id)
            if item.mb_trackid:
                lookup[item.mb_trackid] = (album.id, item.id)
    return albums, lookup


# --- Listening history --------------------------------------------------------


def read_events(url):
    with urlopen(url.rstrip("/") + "/events", timeout=30) as response:
        events = json.load(response)
    for event in events:
        event["time"] = datetime.fromisoformat(event["time"])
    return events


def count_plays_and_skips(albums, lookup, events):
    """Fill in each album's plays and skips (see Definitions in the README).

    Played: every track finished, in album order, with no other album's track
    started in between. Skipped: a track of a different album was started while
    the album was playing and not yet played to its end. Stopping playback and
    starting the same album over are not skips.
    """
    album_id, position, dirty = None, 0, False
    for event in events:
        album, item = lookup.get(event.get("musicbrainz_trackid") or "") or lookup.get(
            event["file"], (None, None)
        )
        if event["type"] == "start" and album != album_id:
            if album_id is not None and dirty and album is not None:
                albums[album_id].skips.append(event["time"])
            album_id, position, dirty = album, 0, False
        if album is None or album != album_id:
            continue
        if event["type"] == "start":
            dirty = True
        elif event["type"] == "finish":
            tracks = albums[album].tracks
            if item == tracks[position]:
                position += 1
            elif item == tracks[0]:  # started over
                position = 1
            else:
                position = 0
            if position == len(tracks):
                albums[album].plays.append(event["time"])
                position, dirty = 0, False


# --- Playlists ----------------------------------------------------------------


def since(times, start):
    return sum(1 for t in times if t >= start)


def to_discover(albums, now):
    found = [a for a in albums if a.added >= now - MONTH and not a.plays]
    return sorted(found, key=lambda a: a.added, reverse=True)


def to_refurbish(albums, now):
    found = [a for a in albums if a.added >= now - SEASON and 1 <= len(a.skips) <= 3]
    return sorted(found, key=lambda a: a.added, reverse=True)


def to_delete(albums, now):
    found = [a for a in albums if since(a.skips, now - MONTH) > 3]
    return sorted(found, key=lambda a: since(a.skips, now - MONTH), reverse=True)


def most_played(limit, period=None):
    def select(albums, now):
        start = now - period if period else datetime.min.replace(tzinfo=timezone.utc)
        played = [(since(a.plays, start), max(a.plays), a) for a in albums if since(a.plays, start)]
        played.sort(key=lambda x: (x[0], x[1]), reverse=True)  # ties: most recently played
        return [a for *_, a in played][:limit]

    return select


PLAYLISTS = {
    "To Discover": to_discover,
    "To Refurbish": to_refurbish,
    "To Delete": to_delete,
    "Flavor of the Month": most_played(5, MONTH),
    "Flavor of the Season": most_played(15, SEASON),
    "Flavor of the Year": most_played(50, YEAR),
    "Top 10": most_played(10),
    "Top 50": most_played(50),
    "Top 250": most_played(250),
}


def find(name):
    """Look up a playlist name, ignoring case, spaces and hyphens."""
    simple = lambda s: re.sub(r"[^a-z0-9]+", "", s.lower())
    for playlist in PLAYLISTS:
        if simple(playlist) == simple(name):
            return playlist
    raise KeyError(name)


def write_m3u(directory, name, albums):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.m3u"
    temporary = path.with_suffix(".m3u.tmp")
    lines = ["#EXTM3U"] + [p for album in albums for p in album.paths]
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary.replace(path)
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="smart-playlists",
        description="Write the smart playlists as m3u files to $PLAYLISTS_DIR.",
    )
    parser.add_argument("name", nargs="?", help="only this playlist (default: all)")
    parser.add_argument(
        "--shuffle",
        action="store_true",
        help="shuffle the order of the albums (tracks stay in album order)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="list the albums")
    args = parser.parse_args(argv)

    names = list(PLAYLISTS)
    if args.name:
        try:
            names = [find(args.name)]
        except KeyError:
            parser.error(f"unknown playlist {args.name!r}; choose from: {', '.join(PLAYLISTS)}")

    directory = Path(
        os.environ.get("PLAYLISTS_DIR") or Path.home() / ".local/share/mpd/playlists"
    ).expanduser()
    albums, lookup = read_library()
    events = read_events(os.environ.get("LISTENING_HISTORY_URL", "http://localhost:8737"))
    count_plays_and_skips(albums, lookup, events)

    now = datetime.now(timezone.utc)
    for name in names:
        selected = PLAYLISTS[name](list(albums.values()), now)
        if args.shuffle:
            random.shuffle(selected)
        path = write_m3u(directory, name, selected)
        print(f"{name}: {len(selected)} albums -> {path}")
        if args.verbose:
            for album in selected:
                print(f"  {album.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

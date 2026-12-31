"""Curator: builds the playlists from the listening history
and the music library, and writes them as m3u files."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse
import json
import os
import random
import re
import sys

from rotation_fm import events as stream
from rotation_fm.events import Events

MONTH = timedelta(days=30)
SEASON = timedelta(days=90)
YEAR = timedelta(days=365)


# --- Music library (beets) ---------------------------------------------------


@dataclass
class Album:
    id: int
    name: str  # "Album Artist - Album", for display
    tracks: list  # beets item ids, in album order
    paths: list  # absolute file paths, in album order
    plays: list = field(default_factory=list)  # times of full plays
    skips: list = field(default_factory=list)  # times of skips
    heard: bool = False  # any of its tracks played to the end
    artist: str = ""
    album: str = ""
    musicbrainz_albumid: str = ""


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
            tracks=[item.id for item in items],
            paths=paths,
            artist=album.albumartist,
            album=album.album,
            musicbrainz_albumid=album.mb_albumid or "",
        )
        for item, path in zip(items, paths):
            lookup[os.path.relpath(path, directory)] = (album.id, item.id)
            if item.mb_trackid:
                lookup[item.mb_trackid] = (album.id, item.id)
    return albums, lookup


# --- Listening history --------------------------------------------------------


TRACKS = ("started", "finished", "interrupted")  # what counting plays and skips needs


def read_events():
    """The MPD tracker's track events, oldest first: kind as type, and
    the details (file, musicbrainz_trackid, ...) beside it."""
    return [{**e["details"], "type": e["kind"], "time": datetime.fromisoformat(e["time"])}
            for e in stream.read(app="mpd-tracker") if e["kind"] in TRACKS]


def count_plays_and_skips(albums, lookup, events):
    """Fill in each album's plays and skips (see Definitions in the README).

    Played: every track finished, in album order, with no other album's track
    started in between. Skipped: a track of a different album was started while
    the album was playing and not yet played to its end. Stopping playback and
    starting the same album over are not skips.
    """
    album_id, position, dirty = None, 0, False
    # At the same moment, a track ends before the next one starts: the
    # tracker records both in one update, the stream may hold them reversed.
    for event in sorted(events, key=lambda e: (e["time"], e["type"] == "started")):
        album, item = lookup.get(event.get("musicbrainz_trackid") or "") or lookup.get(
            event["file"], (None, None)
        )
        if event["type"] == "started" and album != album_id:
            if album_id is not None and dirty and album is not None:
                albums[album_id].skips.append(event["time"])
            album_id, position, dirty = album, 0, False
        if album is not None and event["type"] == "finished":
            albums[album].heard = True
        if album is None or album != album_id:
            continue
        if event["type"] == "started":
            dirty = True
        elif event["type"] == "finished":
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


def most_played(limit, period=None):
    def select(albums, now):
        start = now - period if period else datetime.min.replace(tzinfo=timezone.utc)
        played = [(since(a.plays, start), max(a.plays), a) for a in albums if since(a.plays, start)]
        played.sort(key=lambda x: (x[0], x[1]), reverse=True)  # ties: most recently played
        return [a for *_, a in played][:limit]

    return select


def unplayed(albums, now):
    return sorted((a for a in albums if not a.heard), key=lambda a: a.name.casefold())


def second_chance(albums, now):
    """Played exactly once, more than a month ago: the longest waiting first."""
    chosen = [a for a in albums if len(a.plays) == 1 and a.plays[0] < now - MONTH]
    return sorted(chosen, key=lambda a: a.plays[0])


def discarded(albums, now):
    """Skipped at least twice and never played: most skipped first."""
    chosen = [a for a in albums if len(a.skips) >= 2 and not a.plays]
    return sorted(chosen, key=lambda a: (len(a.skips), max(a.skips)), reverse=True)


def forgotten(albums, now):
    """Played at least 3 times, but not in the past year: most played first."""
    chosen = [a for a in albums if len(a.plays) >= 3 and max(a.plays) < now - YEAR]
    return sorted(chosen, key=lambda a: (len(a.plays), max(a.plays)), reverse=True)


def quarters(times):
    return {(t.year, (t.month - 1) // 3) for t in times}


def keepers(albums, now):
    """Played in at least 3 different quarters: the most quarters first."""
    chosen = [a for a in albums if len(quarters(a.plays)) >= 3]
    return sorted(chosen, key=lambda a: (len(quarters(a.plays)), len(a.plays), max(a.plays)), reverse=True)


PLAYLISTS = {
    "Flavor of the Month": most_played(5, MONTH),
    "Flavor of the Season": most_played(15, SEASON),
    "Flavor of the Year": most_played(50, YEAR),
    "Top 10": most_played(10),
    "Top 50": most_played(50),
    "Top 250": most_played(250),
    "Unplayed": unplayed,
    "Second Chance": second_chance,
    "Discarded": discarded,
    "Forgotten": forgotten,
    "Keepers": keepers,
}


# --- Statistics ---------------------------------------------------------------

ORDERS = ("plays", "least", "skips")


def stats(albums, by="plays"):
    """The albums in one of the orders of `curator stats` (see the README)."""
    if by == "plays":
        chosen = [a for a in albums if a.plays]
        return sorted(chosen, key=lambda a: (len(a.plays), max(a.plays)), reverse=True)
    if by == "least":
        chosen = [a for a in albums if a.plays]
        return sorted(chosen, key=lambda a: (len(a.plays), max(a.plays)))
    chosen = [a for a in albums if a.skips]
    return sorted(chosen, key=lambda a: (len(a.skips), max(a.skips)), reverse=True)


def numbers(album):
    """An album's numbers, for `curator stats --json`."""
    def when(times, pick):
        return pick(times).isoformat() if times else None
    return {"artist": album.artist, "album": album.album, "musicbrainz_albumid": album.musicbrainz_albumid or None,
            "plays": len(album.plays), "skips": len(album.skips),
            "first_played": when(album.plays, min), "last_played": when(album.plays, max),
            "last_skipped": when(album.skips, max)}


def numbers_line(album):
    plays = f"{len(album.plays):>2}▶" if album.plays else "   "
    skips = f"{len(album.skips):>2}⏭" if album.skips else "   "
    last = f"last played {max(album.plays):%Y-%m-%d}" if album.plays else "never played"
    return f"{plays} {skips}  {album.name}  {last}"


def now():
    return datetime.now(timezone.utc)


def counted():
    """Every album, with its plays and skips counted."""
    albums, lookup = read_library()
    try:
        events = read_events()
    except Exception as error:
        sys.exit(f"curator: can't read what was played: {error}")
    count_plays_and_skips(albums, lookup, events)
    return albums


def stats_main(argv):
    parser = argparse.ArgumentParser(prog="curator stats", description="List the albums with their plays and skips.")
    parser.add_argument("--by", choices=ORDERS, default="plays",
                        help="most played first (plays), least played first (least), most skipped first (skips)")
    parser.add_argument("--limit", type=int, help="only the first this many albums")
    parser.add_argument("--json", action="store_true", help="one JSON object per album and line")
    args = parser.parse_args(argv)
    selected = stats(list(counted().values()), args.by)[:args.limit]
    for album in selected:
        print(json.dumps(numbers(album)) if args.json else numbers_line(album))
    return 0


def find(name):
    """Look up a playlist name, ignoring case, spaces and hyphens."""
    simple = lambda s: re.sub(r"[^a-z0-9]+", "", s.lower())
    for playlist in PLAYLISTS:
        if simple(playlist) == simple(name):
            return playlist
    raise KeyError(name)


def charted(albums):
    """A playlist's albums, for its event: in order, each with its rank."""
    return [{"rank": rank, "artist": a.artist, "album": a.album,
             "musicbrainz_albumid": a.musicbrainz_albumid or None} for rank, a in enumerate(albums, 1)]


def write_m3u(directory, name, albums):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.m3u"
    temporary = path.with_suffix(".m3u.tmp")
    lines = ["#EXTM3U"] + [p for album in albums for p in album.paths]
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary.replace(path)
    return path


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["stats"]:
        return stats_main(argv[1:])
    parser = argparse.ArgumentParser(
        prog="curator",
        description="Write the playlists as m3u files to $PLAYLISTS_DIR.",
    )
    parser.add_argument("name", nargs="?", help="only this playlist (default: all)")
    parser.add_argument(
        "--shuffle",
        action="store_true",
        help="shuffle the order of the albums (tracks stay in album order)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="list the albums")
    parser.add_argument("--list", action="store_true", help="only print the playlists' names")
    parser.epilog = "curator stats --help: the albums with their plays and skips"
    args = parser.parse_args(argv)
    if args.list:
        print("\n".join(PLAYLISTS))
        return 0

    names = list(PLAYLISTS)
    if args.name:
        try:
            names = [find(args.name)]
        except KeyError:
            parser.error(f"unknown playlist {args.name!r}; choose from: {', '.join(PLAYLISTS)}")

    directory = Path(
        os.environ.get("PLAYLISTS_DIR") or Path.home() / ".local/share/mpd/playlists"
    ).expanduser()
    albums = counted()
    events = Events("curator")
    for name in names:
        selected = PLAYLISTS[name](list(albums.values()), now())
        if args.shuffle:
            random.shuffle(selected)
        path = write_m3u(directory, name, selected)
        events.record("generated", playlist=name, shuffled=args.shuffle, albums=charted(selected))
        print(f"{name}: {len(selected)} albums -> {path}")
        if args.verbose:
            for album in selected:
                print(f"  {album.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

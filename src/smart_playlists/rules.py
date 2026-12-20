"""The available smart playlists (see playlists/README.md)."""

from dataclasses import dataclass
from datetime import timedelta
import re

MONTH = timedelta(days=30)
SEASON = timedelta(days=90)
YEAR = timedelta(days=365)


@dataclass
class Entry:
    """An album with its listening history, as the rules see it."""

    album: object  # library.Album
    plays: list
    skips: list


def _since(dates, start):
    return sum(1 for d in dates if d >= start)


def _added_since(entry, start):
    return entry.album.added is not None and entry.album.added >= start


def _by_added(entries):
    return sorted(entries, key=lambda e: e.album.added, reverse=True)


def to_discover(entries, now):
    return _by_added(e for e in entries if _added_since(e, now - MONTH) and not e.plays)


def to_refurbish(entries, now):
    return _by_added(
        e for e in entries if _added_since(e, now - SEASON) and 1 <= len(e.skips) <= 3
    )


def to_delete(entries, now):
    counted = [(_since(e.skips, now - MONTH), e) for e in entries]
    return [e for n, e in sorted(counted, key=lambda x: -x[0]) if n > 3]


def most_played(period=None, limit=None):
    def select(entries, now):
        start = now - period if period else None
        counted = []
        for e in entries:
            plays = [p for p in e.plays if start is None or p >= start]
            if plays:
                counted.append((len(plays), max(plays), e))
        counted.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [e for *_, e in counted][:limit]

    return select


PLAYLISTS = {
    "To Discover": to_discover,
    "To Refurbish": to_refurbish,
    "To Delete": to_delete,
    "Flavor of the Month": most_played(MONTH),
    "Flavor of the Season": most_played(SEASON),
    "Flavor of the Year": most_played(YEAR),
    "Top 10": most_played(limit=10),
    "Top 50": most_played(limit=50),
    "Top 250": most_played(limit=250),
}


def _normalize(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def find(name):
    """Look up a playlist by name, ignoring case, spaces and hyphens."""
    wanted = _normalize(name)
    for playlist in PLAYLISTS:
        if _normalize(playlist) == wanted:
            return playlist
    raise KeyError(name)

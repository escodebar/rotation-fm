"""Albums in MPD's library."""

from dataclasses import dataclass
from datetime import datetime

from .albums import album_key, number, tag


@dataclass
class Album:
    key: str
    files: list  # in album order
    added: datetime | None  # when the album was added to the library


def _added(song):
    # MPD >= 0.24 reports when a file was added; older versions only the
    # modification time.
    value = tag(song, "added") or tag(song, "last-modified")
    return datetime.fromisoformat(value) if value else None


def albums(songs):
    """Group MPD song entries (e.g. from listallinfo) into albums."""
    grouped = {}
    for song in songs:
        if "file" not in song or (key := album_key(song)) is None:
            continue
        grouped.setdefault(key, []).append(song)
    result = {}
    for key, entries in grouped.items():
        entries.sort(key=lambda s: (number(s.get("disc")), number(s.get("track")), s["file"]))
        dates = [d for s in entries if (d := _added(s))]
        result[key] = Album(key, [s["file"] for s in entries], min(dates) if dates else None)
    return result


def read(client):
    return albums(client.listallinfo())

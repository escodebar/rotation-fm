from datetime import datetime, timedelta, timezone

from smart_playlists.database import Event

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)


def at(**delta):
    """A time relative to NOW, e.g. at(days=-3)."""
    return NOW + timedelta(**delta)


def song(file, album="Album", artist="Artist", track="1", duration=200.0, id=None):
    return {
        "file": file,
        "album": album,
        "albumartist": artist,
        "track": track,
        "duration": str(duration),
        "id": id or file,
    }


def key(album="Album", artist="Artist"):
    return f"{artist} / {album}"


def listen(album, files, start, finish=None, gap=timedelta(minutes=4)):
    """Events for playing `files` of `album` in order; the first `finish` of
    them (default all) to their end, the next one interrupted."""
    finish = len(files) if finish is None else finish
    events, time = [], start
    for index, file in enumerate(files):
        events.append(Event(time, "start", file, album, str(index + 1), 0.0))
        time += gap
        if index < finish:
            events.append(Event(time, "finish", file, album, str(index + 1), 240.0))
        else:
            events.append(Event(time, "interrupt", file, album, str(index + 1), 30.0))
            break
    return events

"""Derive album plays and skips from raw events.

Definitions (see playlists/README.md):

- An album is *played* when every track was played to its end, in album
  order, without a track from another album in between. Pauses, stops and gaps
  in time do not break a play.
- An album is *skipped* when, while it was playing, a track from a different
  album was started before the album was played to its end.
"""

from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class History:
    plays: list = field(default_factory=list)  # datetimes of full plays
    skips: list = field(default_factory=list)  # datetimes of skips


@dataclass
class _Run:
    album: str | None
    position: int = 0  # how many tracks, in order, were finished so far
    dirty: bool = False  # a track was started since the last full play


def album_histories(events, tracklists):
    """Map album key -> History.

    events: oldest first. tracklists: album key -> files in album order.
    """
    histories = defaultdict(History)
    run = _Run(album=None)
    for event in events:
        if event.type == "start" and event.album != run.album:
            if run.album is not None and run.dirty and event.album is not None:
                histories[run.album].skips.append(event.time)
            run = _Run(album=event.album)
        if event.album is None or event.album != run.album:
            continue
        if event.type == "start":
            run.dirty = True
        elif event.type == "finish":
            tracks = tracklists.get(event.album)
            if not tracks:
                continue
            if event.file == tracks[run.position]:
                run.position += 1
            elif event.file == tracks[0]:  # started over from the first track
                run.position = 1
            else:
                run.position = 0
            if run.position == len(tracks):
                histories[event.album].plays.append(event.time)
                run.position, run.dirty = 0, False
    return dict(histories)

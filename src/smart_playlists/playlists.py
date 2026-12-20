"""`smart-playlists update`: build the smart playlists and save them in MPD."""

from datetime import datetime, timezone

import mpd

from . import database, library, rules
from .history import History, album_histories


def build(albums, events, now, names=None):
    """Return playlist name -> files, for the given playlists (default: all)."""
    histories = album_histories(events, {k: a.files for k, a in albums.items()})
    entries = []
    for key, album in albums.items():
        history = histories.get(key, History())
        entries.append(rules.Entry(album, history.plays, history.skips))
    result = {}
    for name in names or rules.PLAYLISTS:
        selected = rules.PLAYLISTS[name](entries, now)
        result[name] = [file for entry in selected for file in entry.album.files]
    return result


def save(client, name, files):
    """Replace an MPD stored playlist; an empty playlist is removed."""
    try:
        client.rm(name)
    except mpd.CommandError:  # it did not exist yet
        pass
    if files:
        client.command_list_ok_begin()
        for file in files:
            client.playlistadd(name, file)
        client.command_list_end()


def update(client, connection, names=None, now=None):
    now = now or datetime.now(timezone.utc)
    albums = library.read(client)
    playlists = build(albums, list(database.events(connection)), now, names)
    for name, files in playlists.items():
        save(client, name, files)
    return playlists

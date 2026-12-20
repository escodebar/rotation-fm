"""Album identity, shared by the listener and the playlists command."""


def tag(song, name):
    """Return a single tag value; MPD returns a list for multi-valued tags."""
    value = song.get(name)
    if isinstance(value, list):
        value = value[0] if value else None
    return value or None


def album_key(song):
    """Identify the album a song belongs to, or None if it has no album tag.

    The MusicBrainz album id is used when present; otherwise the album artist
    (falling back to the artist) and the album title.
    """
    mbid = tag(song, "musicbrainz_albumid")
    if mbid:
        return f"mbid:{mbid}"
    album = tag(song, "album")
    if not album:
        return None
    artist = tag(song, "albumartist") or tag(song, "artist") or ""
    return f"{artist} / {album}"


def number(value):
    """Parse a track or disc tag such as '3' or '3/12'; 0 if missing."""
    if isinstance(value, list):
        value = value[0] if value else None
    try:
        return int(str(value).split("/")[0])
    except (TypeError, ValueError):
        return 0

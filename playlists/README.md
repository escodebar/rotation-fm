# Playlists

The `smart-playlists update [<name>]` command (see the
[main README](../README.md#commands)).

1. Read the events from the [database](../database/README.md).
2. Derive per album: full plays and skips, each with its date.
3. Read when each album was added to the library (source still to be decided:
   MPD's own record of when files were added, or beets).
4. Apply the rules of each [available playlist](../README.md#available-playlists).
5. Save each result as an MPD stored playlist: albums in the playlist's order,
   tracks within an album in album order.

Running it again replaces the playlists with fresh results.

## Deriving album plays and skips (draft)

Following the [definitions](../README.md#definitions):

- **Played:** every track of the album was played to its end, in order, without
  another album in between.
- **Skipped:** while an album was playing, a track from a different album was
  started before the album's last track finished.

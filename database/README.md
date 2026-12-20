# Database

A single SQLite file holding the **raw playback events** recorded by the
[listener](../listener/README.md). The [playlists](../playlists/README.md)
command reads it to work out album plays and skips.

## Why raw events

Only facts are stored ("this track started / finished / was interrupted at this
time"). Whether an album counts as *played* or *skipped* is derived at query
time from the [definitions](../playlists/README.md#definitions).
If a definition changes later, the whole history is re-evaluated with it.

## Events

| Field       | Meaning                                                        |
|-------------|----------------------------------------------------------------|
| `time`      | When it happened (UTC)                                         |
| `type`      | `start`, `finish`, `interrupt`                                 |
| `file`      | The track's path as MPD knows it                               |
| `album`     | Album identity: MusicBrainz album id, else album artist + album |
| `track`     | Track number on the album                                      |
| `elapsed`   | Seconds played when the event was recorded                     |

- `start`: a track began playing.
- `finish`: a track played to its end.
- `interrupt`: a track stopped before its end (another track was chosen, or
  playback stopped).

## Location

`~/.local/share/smart-playlists/events.db` (or `$XDG_DATA_HOME/...`); set
`SMART_PLAYLISTS_DB` to use another file. It is created on first use.

## Code

`src/smart_playlists/database.py`.

# Listening History

This is a database containing the listening history. It stores all the
necessary events to create the playlists.

The other components only talk to it through its HTTP API; how the events are
stored is an implementation detail.

## Running it

```bash
listening-history
```

## API

`POST /events` stores one event, sent as a JSON object:

| Field                 | Meaning                                                  |
|-----------------------|----------------------------------------------------------|
| `type`                | `start`, `finish`, `interrupt`, `pause`, `resume`, `seek`, `volume`, `lost MPD` or `found MPD` (see the [tracker](../listening-tracker/README.md)) |
| `file`                | The track's path as MPD knows it (relative to the music directory); required, except for `volume`, `lost MPD` and `found MPD` |
| `time`                | When it happened, ISO 8601 with timezone (default: now). Send local time: its offset is kept as `utc_offset` (minutes) |
| `musicbrainz_trackid` | The track's MusicBrainz id, if tagged                    |
| `listened`            | Seconds actually listened                                |
| `duration`            | The track's length in seconds                            |
| anything else         | Kept as it is and returned with the event: `reason`, `position`, `from`, `to`, `paused` |

`GET /events` returns all events as a JSON list, oldest first, each with its
`id`, `time` in UTC and `utc_offset` (`null` for events recorded before the
offset was kept). Optional
`?since=` (included) and `?until=` (excluded), ISO 8601 with timezone, limit
the time range.

```bash
curl -X POST localhost:8737/events -d '{"type": "start", "file": "A/1.flac"}'
curl 'localhost:8737/events?since=2026-12-01T00:00:00Z'
```

## Configuration

| Environment variable    | Default                                         |
|-------------------------|-------------------------------------------------|
| `LISTENING_HISTORY_URL` | `http://localhost:8737` (where it listens)      |
| `LISTENING_HISTORY_DB`  | `~/.local/share/rotation-fm/listening-history.db` |

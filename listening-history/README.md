# Listening History

This is a database containing the listening history. It stores all the
necessary events to create the smart playlists.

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
| `type`                | `start`, `finish` or `interrupt`                         |
| `file`                | The track's path as MPD knows it (relative to the music directory) |
| `time`                | When it happened, ISO 8601 with timezone (default: now)  |
| `musicbrainz_trackid` | The track's MusicBrainz id, if tagged                    |
| `listened`            | Seconds actually listened                                |
| `duration`            | The track's length in seconds                            |

`GET /events` returns all events as a JSON list, oldest first. Optional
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
| `LISTENING_HISTORY_DB`  | `~/.local/share/oldaq-music/listening-history.db` |

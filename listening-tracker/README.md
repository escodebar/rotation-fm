# Listening Tracker

`oldaq.music.listening_tracker` is a small long-running service. It follows
MPD's player state and writes events to the listening history.

## Behavior

- Connects to MPD and waits for player changes (play, pause, seek, next track,
  stop).
- A track that starts playing: `start`.
- A track that played to its end: `finish`.
- A track that stopped before its end (another track chosen, playback
  stopped): `interrupt`, with how far it got.
- Time spent paused doesn't count as listened.
- Seeking to the end of a track doesn't count as finishing it.
- If MPD goes away, the current track is closed off and the listener keeps
  retrying every 10 seconds.

## Running it

```bash
listening-tracker
```

It keeps events in memory while the listening history is unreachable and sends
them once it is back.

## Configuration

| Environment variable    | Default                                       |
|-------------------------|-----------------------------------------------|
| `MPD_HOST`              | `localhost` (`password@host` also works)      |
| `MPD_PORT`              | `6600`                                        |
| `LISTENING_HISTORY_URL` | `http://localhost:8737`                       |

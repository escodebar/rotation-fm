# Listening Tracker

`oldaq.music.listening_tracker` is a small long-running service. It follows
MPD's player state and writes events to the listening history.

## Behavior

- Connects to MPD and waits for player changes (play, pause, seek, next track,
  stop).
- A track that starts playing: `start`.
- A track that played to its end: `finish`.
- A track that stopped before its end: `interrupt`, with how far it got and
  why (`reason`): `another track` was chosen, playback was `stopped`, or
  `MPD went away`.
- Pausing: `pause`, with how far into the track (`position`, seconds).
  Playing again: `resume`, with the position and how long it was paused
  (`paused`, seconds).
- Jumping within a track: `seek`, `from` one position `to` another.
- The volume changing, however it was changed (dj, the bot, `mpc`, a phone
  app): `volume`, `from` and `to` (percent). Only with a mixer in MPD.
- Losing MPD: `lost MPD`; reaching it again (also when the tracker starts):
  `found MPD`. Between the two, nothing could be recorded.
- Time spent paused doesn't count as listened.
- Seeking to the end of a track doesn't count as finishing it.
- If MPD goes away, the current track is closed off and the listener keeps
  retrying every 10 seconds.

Every event carries the local time with its offset from UTC, so the history
knows a Friday night from a Saturday morning.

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

# Listening Tracker

`oldaq.music.listening_tracker` is a small long-running service. It follows
MPD's player state and publishes what was played as [events](../events/README.md)
(`app` `listening-tracker`, `who` and `via` `mpd`), with the track's file,
MusicBrainz id, length and how much of it was heard in their details.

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

Every event carries the local time with its offset from UTC, so a Friday
night stays a Friday night.

## Running it

```bash
listening-tracker
```

While NATS is unreachable, events wait and go out once it's back (see
[events](../events/README.md)).

## Configuration

| Environment variable    | Default                                       |
|-------------------------|-----------------------------------------------|
| `MPD_HOST`              | `localhost` (`password@host` also works)      |
| `MPD_PORT`              | `6600`                                        |
| `LISTENING_TRACKER_STATE` | `~/.local/share/rotation-fm/listening-tracker`: where unsent events wait |
| `ROTATION_FM_MQTT`, ... | see [events](../events/README.md)             |

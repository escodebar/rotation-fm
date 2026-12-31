# MPD Tracker

`rotation_fm.mpd_tracker` is a small long-running service. It follows
MPD's player state and publishes what was played as [events](../events/README.md)
(`app` `mpd-tracker`, `who` and `via` `mpd`), with the track's file,
MusicBrainz id, length and how much of it was heard in their details. It was
called the listening tracker (`listening-tracker`); its events moved to the
new name with [`rotation-fm-events rename`](../events/README.md#renaming-an-application). It also
records what plays through [AirPlay](#airplay).

## Behavior

- Connects to MPD and waits for player changes (play, pause, seek, next track,
  stop).
- A track that starts playing: `started`.
- A track that played to its end: `finished`.
- A track that stopped before its end: `interrupted`, with how far it got and
  why (`reason`): `another track` was chosen, playback was `stopped`, or
  `MPD went away`.
- Pausing: `paused`, with how far into the track (`position`, seconds).
  Playing again: `resumed`, with the position and how long it was paused
  (`paused`, seconds).
- Jumping within a track: `jumped`, `from` one position `to` another.
- The volume changing, however it was changed (dj, the bot, `mpc`, a phone
  app): `changed volume`, `from` and `to` (percent). Only with a mixer in MPD.
- Losing MPD: `lost MPD`; reaching it again (also when the tracker starts):
  `found MPD`. Between the two, nothing could be recorded.
- Time spent paused doesn't count as listened.
- Seeking to the end of a track doesn't count as finishing it.
- If MPD goes away, the current track is closed off and the listener keeps
  retrying every 10 seconds.

Every event carries the local time with its offset from UTC, so a Friday
night stays a Friday night.

## AirPlay

When the machine is also an [AirPlay speaker](../../docs/airplay.md),
shairport-sync publishes what the phone's app sends to NATS (subjects
`airplay.>`); the tracker listens there and records it, `via` `airplay`, `who`
the phone's name ("Joe's iPhone"). There's no file: the details are what the
app sent, `title`, `artist`, `album` and `genre`, each only if it was sent.

- A song that starts playing: `start`.
- A song that stops playing: `end`, with how long it played (`listened`,
  seconds) and why (`reason`): `another song` started, or playback was
  `stopped`. Not `finish` or `interrupt`: AirPlay doesn't pass on a song's
  length, so the tracker can't tell a song that ended from one skipped.
- Pausing and playing again: `pause` and `resume`, with how long it was
  paused (`paused`, seconds).
- Time spent paused doesn't count as listened.

While NATS is away, nothing from AirPlay reaches the tracker, so nothing is
recorded; MPD's plays are still recorded and wait.

## Running it

```bash
mpd-tracker
```

While NATS is unreachable, events wait and go out once it's back (see
[events](../events/README.md)).

## Configuration

| Environment variable    | Default                                       |
|-------------------------|-----------------------------------------------|
| `MPD_HOST`              | `localhost` (`password@host` also works)      |
| `MPD_PORT`              | `6600`                                        |
| `MPD_TRACKER_STATE` | `~/.local/share/rotation-fm/mpd-tracker`: where unsent events wait |
| `ROTATION_FM_MQTT`, ... | see [events](../events/README.md)             |

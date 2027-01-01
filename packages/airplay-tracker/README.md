# AirPlay Tracker

`rotation_fm.airplay_tracker` is a small long-running service, the
[MPD tracker](../mpd-tracker/README.md)'s counterpart for
[AirPlay](../../docs/airplay.md). shairport-sync, the AirPlay receiver,
publishes what the phone's app sends to NATS (subjects `airplay.>`: one
message per field, `airplay.title`, `airplay.artist`, ...); the AirPlay
tracker listens there, puts each song together, and publishes it as
[events](../events/README.md) (`app` `airplay-tracker`, `via` `airplay`).

## Behavior

- A song that starts playing: `started`, with what the app sent: `title`,
  `artist`, `album` and `genre`, each only if it was sent. There's no file:
  the song needn't be in the library. Sound without song information (a
  Mac sending all its sound to the speaker) isn't recorded.
- A song that stops playing: `ended`, with how long it played (`listened`,
  seconds) and why (`reason`): `another song` started, or playback was
  `stopped`. Not `finished` or `interrupted`: shairport-sync doesn't pass
  on a song's length, so the tracker can't tell a song that ended from one
  skipped.
- Pausing and playing again: `paused` and `resumed`, together, once the same
  song plays again, with how long it was paused (`paused`, seconds). Time
  spent paused doesn't count as listened. A song paused that doesn't play
  again (another song, no song, another device playing) ended when it was
  paused: `ended`, `stopped`.
- The phone stops its stream to pause, and on some skips stops it and starts
  a new one at once: a stream back within 5 seconds isn't a pause.
- Who: the device playing, `who` `airplay:<its id>`, and `who_name` its
  name, if AirPlay sends them (see below).

The tracker reads shairport-sync's messages with a reader for the AirPlay
version the speaker runs: `airplay-tracker --airplay 1` (the default) or
`--airplay 2`. Both record the same events; only reading them differs.

### AirPlay 1

What an iPhone sends over AirPlay 1 (one MQTT message per field, `--`
meaning empty):

- **A song**: a block of `track_id`, `album`, `artist`, `genre` and `title`.
  A new `track_id` is a new song. Each block comes twice, and the previous
  song's block once more just before the next song's. A block with an empty
  `track_id` (`0000000000000000`) means no song.
- **Playing**: `play_start` when the stream begins, `play_end` when it
  stops. A pause is a stream ending, and a new one starting on the same
  `track_id` when it plays again.
- **Who**: `dacp_id`, with each stream. It stays the same while the device
  keeps playing to the speaker, across pauses; it may change when it
  connects again another day. No name: `who` is `airplay:<DACP id>` alone.

### AirPlay 2

What an iPhone sends over AirPlay 2:

- **A song**: `album`, `title` and `artist`, usually in that order, no
  `track_id` and no `genre`. A song is its title, artist and album; as with
  AirPlay 1, each comes more than once, the previous song's once more before
  the next.
- **Playing**: `play_start` and `play_end`, as with AirPlay 1. On some skips
  the stream stops and starts again within a second.
- **Who**: `client_device_id`, the same for a device every time, and
  `client_name`, its name ("Joe's iPhone"): `who` `airplay:<device id>`,
  `who_name` the name. (It also sends the device's MAC address, which isn't
  recorded.)

## Running it

```bash
airplay-tracker              # AirPlay 1
airplay-tracker --airplay 2  # AirPlay 2
```

It needs NATS: that's where AirPlay reaches it. While NATS is away, nothing
from AirPlay arrives, so nothing is recorded. The
[home-manager module](../../modules/home-manager/README.md) runs it with
`services.rotation-fm.airplay.enable`, for `airplay.version`.

## Configuration

| Environment variable      | Default                                       |
|---------------------------|-----------------------------------------------|
| `AIRPLAY_TRACKER_STATE`   | `~/.local/share/rotation-fm/airplay-tracker`: where unsent events wait |
| `ROTATION_FM_NATS`, ...   | see [events](../events/README.md): where it listens, too |

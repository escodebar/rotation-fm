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
- Pausing and playing again: `paused` and `resumed`, with how long it was
  paused (`paused`, seconds). Time spent paused doesn't count as listened.
- Who: the device playing, `who` `airplay:<its DACP id>`, without a name:
  AirPlay 1 doesn't send one. The id stays the same while the device keeps
  playing to the speaker, across pauses; it may change when the device
  connects again another day.

### What shairport-sync sends

What the tracker reads, as seen from an iPhone (one MQTT message per field,
`--` meaning empty):

- **A song**: a block of `track_id`, `album`, `artist`, `genre` and `title`.
  A new `track_id` is a new song. Each block comes twice, and the previous
  song's block once more just before the next song's: blocks of the song
  already playing are ignored. A block with an empty `track_id`
  (`0000000000000000`) means no song.
- **Playing**: `play_start` when the stream begins, `play_end` when it
  stops, `active_start` and `active_end` around them. `dacp_id` comes with
  each start.
- **Pausing**: the phone ends the stream (`play_end`) and starts a new one
  when it plays again. So `play_end` is `paused`; a new stream with the
  same `track_id` is `resumed`. A different song, or no song, ends the
  paused one: `ended`, `stopped`, at the moment it was paused.

Every event carries the local time with its offset from UTC, like the MPD
tracker's.

## Running it

```bash
airplay-tracker
```

It needs NATS: that's where AirPlay reaches it. While NATS is away, nothing
from AirPlay arrives, so nothing is recorded. The
[home-manager module](../../modules/home-manager/README.md) runs it with
`services.rotation-fm.airplay.enable`.

## Configuration

| Environment variable      | Default                                       |
|---------------------------|-----------------------------------------------|
| `AIRPLAY_TRACKER_STATE`   | `~/.local/share/rotation-fm/airplay-tracker`: where unsent events wait |
| `ROTATION_FM_NATS`, ...   | see [events](../events/README.md): where it listens, too |

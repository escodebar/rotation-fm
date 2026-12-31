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
  the song needn't be in the library.
- A song that stops playing: `ended`, with how long it played (`listened`,
  seconds) and why (`reason`): `another song` started, or playback was
  `stopped`. Not `finished` or `interrupted`: shairport-sync doesn't pass
  on a song's length, so the tracker can't tell a song that ended from one
  skipped.
- Pausing and playing again: `paused` and `resumed`, with how long it was
  paused (`paused`, seconds). Time spent paused doesn't count as listened.
- Who: the phone, `who` `airplay:<its device id>`, `who_name` its name
  ("Joe's iPhone").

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

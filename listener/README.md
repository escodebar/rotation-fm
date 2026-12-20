# Listener

`smart-playlists listen` is a small long-running service. It follows MPD's
player state and writes [events](../database/README.md#events) to the
database.

## Behavior

- Connects to MPD and waits for player changes (play, pause, seek, next track,
  stop).
- A track that starts playing: `start`.
- A track that played to its end: `finish`. "To its end" means within 5
  seconds of its length (a quarter of it, for tracks under 20 seconds).
- A track that stopped before its end (another track chosen, playback
  stopped): `interrupt`, with how far it got.
- Time spent paused doesn't count as listened. Seeking to the end of a track
  counts as finishing it.
- If MPD goes away, the current track is closed off and the listener keeps
  retrying every 10 seconds.

MPD doesn't tell how far a track got once the next one plays, so the listener
estimates it from the last update and the time since.

Recording happens per track; whether an album was played or skipped is worked
out later by the [playlists](../playlists/README.md) command.

## Running it

Keep it running as a systemd user service:

```bash
cp smart-playlists-listener.service ~/.config/systemd/user/
systemctl --user enable --now smart-playlists-listener
```

## Code

`src/smart_playlists/listener.py`.

# Listener

A small long-running service that follows MPD's player state and writes
[events](../database/README.md#events-draft) to the database.

## Behavior (draft)

- Connects to MPD and waits for player changes (MPD's `idle player`).
- When a new track starts playing: record `start`.
- When a track reaches its end and the next one starts: record `finish`.
- When a track stops before its end (another track chosen, playback stopped):
  record `interrupt` with how far it got.
- If MPD is unreachable, keep retrying; never crash the music setup.

Recording happens per track; album-level meaning (played / skipped) is derived
later by the [playlists](../playlists/README.md) command.

# dj

Plays the smart playlists album by album, from the command line.

```bash
dj play <playlist-name>     # regenerate the playlist and play it
dj play <playlist-name> --shuffle   # ... with the albums in random order
dj skip                     # skip to the next album in the playlist
dj queue <album-name>       # play this album after the current one,
                            # then continue with the playlist
dj playlists                # list the playlists MPD knows
dj import                   # look for new music in the incoming folders
dj pending                  # albums waiting for a decision
dj resolve <id> --release <release-id> | --as-is | --skip
```

- `play` runs the [playlist generator](../../playlist-generator/README.md) for
  that playlist, replaces MPD's queue with it and starts playing from the
  first album. Random and single mode are turned off so albums play in order.
  Playlist names are matched loosely: `flavor-of-the-month` or `"Flavor of the Month"`.
- `skip` jumps to the first track of the next album in the queue. Skipping
  the last album stops playback. Per the
  [definitions](../../playlist-generator/README.md#definitions), this counts as
  skipping the album.
- `import`, `pending` and `resolve` hand over to the
  [music library](../../music-library/README.md#adding-music).
- `queue` finds the album by title (case-insensitive; part of the title works
  if it is unambiguous) and inserts it right after the current album (also
  when paused). If nothing is playing (stopped, or the queue played through),
  it clears the queue and plays the album right away: what was left in the
  queue was already played or abandoned, and doesn't play again after it.

## Configuration

| Environment variable | Default                                  |
|----------------------|------------------------------------------|
| `MPD_HOST`           | `localhost` (`password@host` also works) |
| `MPD_PORT`           | `6600`                                   |

`dj play` also needs what the playlist generator needs (`PLAYLISTS_DIR`
pointing at MPD's `playlist_directory`, the listening history running).

# Playlists

`smart-playlists [<name>]` builds the smart playlists from the recorded
[listening history](../listening-history/README.md) and saves them in
`$PLAYLISTS_DIR` as `.m3u` files (one per playlist, absolute paths), where
every client can play them. Running it again replaces
them with fresh results.

## Definitions

- An album counts as played, if it was listened to from start to end.
- An album counts as skipped, if while playing it, I chose to play a different album
- Most played is based on full plays

## Generated Playlists

To Discover
: contains all the albums added in the past month which were not played yet.

To Refurbish
: contains all the albums added in the past 3 months which were skipped at least once and up to 3 times.

To Delete
: contains all the albums which were skipped more than 3 times in the past month.

Flavor of the Month
: Contains the 5 most played albums from the past month

Flavor of the Season
: Contains the 15 most played albums from the past 3 months

Flavor of the Year
: Contains the 50 most played albums from the past year

Top 10
: Contains the 10 most played albums

Top 50
: Contains the 50 most played albums

Top 250
: Contains the 250 most played albums

## Running it

```bash
smart-playlists            # all playlists
smart-playlists to-discover -v   # one playlist, listing its albums
smart-playlists --shuffle  # albums in random order
```

Without `--shuffle`, albums are in the playlist's own order: newest first for
To Discover and To Refurbish, most skipped first for To Delete, most played
first for the others. With `--shuffle`, the albums are shuffled as a whole:
tracks stay in album order. Each run shuffles anew.

Albums come from the [music library](../music-library/README.md) (beets),
plays and skips from the [listening history](../listening-history/README.md).
Point `PLAYLISTS_DIR` at MPD's `playlist_directory` and the playlists show up
in every MPD client.

## Configuration

| Environment variable    | Default                          |
|-------------------------|----------------------------------|
| `PLAYLISTS_DIR`         | `~/.local/share/mpd/playlists`   |
| `LISTENING_HISTORY_URL` | `http://localhost:8737`          |
| `BEETSDIR`              | beets' own default (`~/.config/beets`) |

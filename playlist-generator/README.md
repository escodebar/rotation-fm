# Playlists

`smart-playlists [<name>]` builds the smart playlists from the recorded
[listening history](../listening-history/README.md) and saves them in
`$PLAYLIST_DIR`, where every client can play them. Running it again replaces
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

# Playlists

`smart-playlists update [<name>]` builds the smart playlists from the recorded
[listening history](../database/README.md) and saves them in MPD, where every
client can play them. Running it again replaces them with fresh results.

## Definitions

- An album counts as played, if it was listened to from start to end.
- An album counts as skipped, if while playing it, I chose to play a different album
- Most played is based on full plays

## Available Playlists

To Discover
: contains all the albums added in the past month which were not played yet.

To Refurbish
: contains all the albums added in the past 3 months which were skipped at least once and up to 3 times.

To Delete
: contains all the albums which were skipped more than 3 times in the past month.

Flavor of the Month
: Contains the most played albums from the past month

Flavor of the Season
: Contains the most played albums from the past 3 months

Flavor of the Year
: Contains the most played albums from the past year

Top 10
: Contains the 10 most played albums

Top 50
: Contains the 50 most played albums

Top 250
: Contains the 250 most played albums

## How the definitions are applied

These are implementation choices; adjust the text above if they don't match
what you intend.

**Played**
- Every track of the album was played to its end, in album order (disc, then
  track number).
- Pausing, stopping, or continuing the next day doesn't break it, as long as
  no track from another album was played in between.
- Playing the album again counts again. Shuffled listening is not a play.

**Skipped**
- A track from a different album was started before the album was played to
  its end.
- Stopping playback is not a skip; neither is starting the same album over.
- Playing a track without an album tag in between is not a skip either, but it
  breaks the play.

**Periods:** a month is 30 days, a season (3 months) 90 days, a year 365 days,
counted back from the moment `update` runs.

**When an album was added:** MPD's record of when its files were added (MPD
0.24 or newer); with older MPD, the files' modification time. For an album,
the earliest of its tracks.

**Order**
- To Discover, To Refurbish: most recently added first.
- To Delete: most skips first.
- Flavor and Top playlists: most plays first; ties go to the most recently
  played. The Flavor playlists include every album played in their period.

**In MPD**
- Each playlist is saved as an MPD stored playlist with the albums' tracks in
  album order.
- A playlist with no albums is removed from MPD rather than saved empty.

## Running it

Run it whenever you like, or daily with the systemd user units in this folder:

```bash
cp smart-playlists-update.service smart-playlists-update.timer ~/.config/systemd/user/
systemctl --user enable --now smart-playlists-update.timer
```

## Code

`src/smart_playlists/`: `history.py` (plays and skips), `rules.py` (the
playlists), `library.py` (albums from MPD), `playlists.py` (the update command).

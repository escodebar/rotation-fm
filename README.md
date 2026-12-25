# Rotation FM

Back in 2013ish I used to have a setup to identify and filter Albums I liked.
Using iTunes' smart playlists feature I created a series of playlists which
would list newly added albums, or the most played albums, discarded albums etc.
This repository aims to reproduce some of that functionality.

## Motivation

People often ask me: But why not spotify?

There are a couple of reasons:

Albums as unit of music
: Many artists put a lot of effort into creating an album. I want to consume
the art by listening to it as it was meant. Listening to single songs does not
feel as immersive as listening to whole albums. While you can tune these
clients to play full albums, the recommendations work only on single songs.

A different way to experience music
: I believe that taste is seasonal. While you might enjoy something right now,
it might get boring in a couple of weeks, but interesting again in a year. With
streaming platforms it is really hard to get to this data and generate
playlists based on that data.

Ownership of music
: If for some reason one of my albums is not available on one of the streaming
platforms, I will be missing something. With this set of smart playlists I can
determine which music is really valuable to me and use it as a filter to later
buy it on vinyl.

## How it works

```
 dj, telegram-bot ─────▶ music-daemon ◀──── listening-tracker ────▶ listening-history
 or any MPD client       (mpd)              records what                   │
                            ▲               you play                       │
                            └──── playlist-generator ◀─────────────────────┘
                                  creates playlists
```

Any MPD client can play the music (`mpc`, ncmpcpp, a phone app): what's played
is recorded at MPD, not in the client, and the smart playlists show up in every
client as MPD playlists. [dj](dj/README.md) plays them album by album from the
command line, the [Telegram bot](telegram-bot/README.md) from your phone.

### Configuration

| Environment variable  | Default                                    |
|-----------------------|--------------------------------------------|
| `MPD_HOST`            | `localhost` (`password@host` also works)   |
| `MPD_PORT`            | `6600`                                     |
| `PLAYLISTS_DIR`       | `~/.local/share/mpd/playlists`             |
| `LISTENING_HISTORY_URL` | `http://localhost:8737`                  |
| `LISTENING_HISTORY_DB`  | `~/.local/share/oldaq-music/listening-history.db` |
| `BEETSDIR`            | `~/.config/beets`                          |
| `LIBRARIAN_INCOMING` | none: folders new music is copied into  |

### Installing it

On NixOS with home-manager, use the [home-manager module](home-manager/README.md):
it runs everything as services that start at boot. Each component is also a
Nix package (`nix build .#dj`, ...).

### Running it

In the dev shell (`nix develop` or `direnv allow`), with MPD running and beets
configured (see [librarian](librarian/README.md)):

```bash
listening-history     # keep running
listening-tracker     # keep running
dj play top-10        # regenerate a playlist and play it
dj skip               # next album
dj queue "Some Album" # play an album after the current one
librarian import      # "look, I brought you this": import new music
```

See [dj](dj/README.md) and the [librarian](librarian/README.md); `smart-playlists` regenerates playlists
without playing them. To do the same from your phone, run the
[Telegram bot](telegram-bot/README.md).

## License

Rotation FM is free software under the GNU General Public License, version 3
or (at your option) any later version: see [`LICENSE`](LICENSE). Use it, build
it on your own hardware, change it and share it; if you distribute it, changed
or not, its source goes with it under the same license.

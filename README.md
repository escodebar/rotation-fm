# Smart Playlists

Back in 2013ish I used to have a setup to identify and filter Albums I liked.
Using iTunes' smart playlists feature I created a series of playlists which would list newly added albums, or the most played albums, discarded albums etc.
This repository aims to reproduce some of that functionality.

## Motivation

People often ask me: But why not spotify?

There are a couple of reasons:

Albums as unit of music
: Many artists put a lot of effort into creating an album. I want to consume the art by listening to it as it was meant. Listening to single songs does not feel as immersive as listening to whole albums. While you can tune these clients to play full albums, the recommendations work only on single songs.

A different way to experience music
: I believe that taste is seasonal. While you might enjoy something right now, it might get boring in a couple of weeks, but interesting again in a year. With streaming platforms it is really hard to get to this data and generate playlists based on that data. 

Ownership of music
: If for some reason one of my albums is not available on one of the streaming platforms, I will be missing something. With this set of smart playlists I can determine which music is really valuable to me and use it as a filter to later buy it on vinyl.

## How it works

```
 MPD client ──controls──▶ MPD ◀──── listener ────▶ events.db
 (any)                   (server)   records what      │
                            ▲       you play          │
                            └──── smart-playlists ◀───┘
                                  update: saves the playlists
```

| Component                          | What it does                                                    |
|------------------------------------|-----------------------------------------------------------------|
| [server](server/README.md)         | MPD: your library, playback, and the saved smart playlists      |
| [listener](listener/README.md)     | Records which tracks you play, finish or interrupt              |
| [database](database/README.md)     | SQLite file holding that playback history                       |
| [playlists](playlists/README.md)   | Turns the history into the [available playlists](playlists/README.md#available-playlists) |
| [client](client/README.md)         | Any MPD client; the playlists show up there                     |

## Usage

```docopt
Smart Playlists.

Usage:
  smart-playlists update [<name>]
  smart-playlists listen
  smart-playlists (-h | --help)
  smart-playlists --version

Options:
  -h --help     Show this screen.
  --version     Show version.
```

- `listen` runs the [listener](listener/README.md); keep it running as a service.
- `update` (re)builds the [smart playlists](playlists/README.md). If a name is
  not provided, all smart playlists are updated. Names are matched loosely:
  `to-discover` and `"To Discover"` both work.

The playlists only fill up as listening history is recorded, so start the
listener first.

### Configuration

| Environment variable  | Default                                    |
|-----------------------|--------------------------------------------|
| `MPD_HOST`            | `localhost` (`password@host` also works)   |
| `MPD_PORT`            | `6600`                                     |
| `SMART_PLAYLISTS_DB`  | `~/.local/share/smart-playlists/events.db` |

### Installation

With Nix:

```bash
nix profile install github:escodebar/smart-playlists
```

or try it without installing: `nix run github:escodebar/smart-playlists -- update`.
The dev shell (`nix develop` / direnv) also puts `smart-playlists` on the path.

Without Nix:

```bash
pipx install git+https://github.com/escodebar/smart-playlists
```

Then set up the listener service and the daily update, see
[listener](listener/README.md#running-it) and
[playlists](playlists/README.md#running-it).

## Development

```bash
nix develop   # or: direnv allow
pytest
```

The end-to-end tests start a real MPD with generated silent tracks; they are
skipped when `mpd` or `ffmpeg` is missing.

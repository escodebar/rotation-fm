# Rotation FM

Back in 2013ish I used to have a setup to identify and filter Albums I liked.
Using iTunes' smart playlists feature I created a series of playlists which
would list newly added albums, or the most played albums, discarded albums etc.
This repository aims to reproduce some of that functionality.

## The playlists

Everything here exists to make these playlists of albums, from what was
actually listened to. They show up in every MPD client.

| Playlist             | Albums                                                  | For                         |
|----------------------|---------------------------------------------------------|-----------------------------|
| Flavor of the Month  | the 5 most played of the past month                     | what I'm into right now     |
| Flavor of the Season | the 15 most played of the past 3 months                 | what I'm into right now     |
| Flavor of the Year   | the 50 most played of the past year                     | what I'm into right now     |
| Top 10, 50 and 250   | the most played ever                                    | my all-time favourites      |
| Unplayed             | not a single track heard yet                            | giving new music a chance   |
| Second Chance        | played once, more than a month ago                      | a second listen before judging |
| Discarded            | skipped at least twice, never heard to the end          | what to remove              |
| Forgotten            | played at least 3 times, but not in the past year       | rediscovering old favourites |
| Keepers              | played in at least 3 different quarters of the year     | what to buy on vinyl        |

The [curator](packages/curator/README.md) makes them; its README has the exact
definitions (what counts as played, skipped, a quarter).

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
platforms, I will be missing something. With this set of playlists I can
determine which music is really valuable to me and use it as a filter to later
buy it on vinyl.

## How it works

- **MPD** plays the music; any client can control it.
- The **MPD tracker** follows MPD and publishes what was played, track
  by track. The **AirPlay tracker** does the same for what plays through
  [AirPlay](docs/airplay.md), if the machine is an AirPlay speaker.
- Every component publishes what happened as [events](packages/events/README.md) to
  **NATS**, which keeps them all in one stream.
- The **curator** reads the albums from the library and what was played from
  the stream, and writes the playlists where MPD finds them.
- The **librarian** brings new music into the library and keeps it sound.

Any MPD client can play the music (`mpc`, ncmpcpp, a phone app): what's played
is recorded at MPD, not in the client, and the playlists show up in every
client as MPD playlists. [dj](packages/dj/README.md) plays them album by album from the
command line, the [Telegram bot](packages/telegram-bot/README.md) from your phone.
[Architecture](docs/architecture.md) shows who accesses what.

## Components

| Folder                                     | What it is                                       |
|--------------------------------------------|--------------------------------------------------|
| [MPD](docs/mpd.md)                         | the music server, and how it's set up            |
| [AirPlay](docs/airplay.md)                 | playing from an iPhone or Mac, and recording it  |
| [mpd-tracker](packages/mpd-tracker/README.md) | follows MPD, publishes what was played      |
| [airplay-tracker](packages/airplay-tracker/README.md) | follows AirPlay, publishes what was played |
| [events](packages/events/README.md)                 | publishing to NATS and reading the stream back   |
| [curator](packages/curator/README.md)               | makes the playlists, and defines them            |
| [librarian](packages/librarian/README.md)           | imports new music, keeps the library sound and tidy |
| [dj](packages/dj/README.md)                         | plays the playlists album by album, from the terminal |
| [telegram-bot](packages/telegram-bot/README.md)     | the same from your phone, for you and your guests |
| [nixos](modules/nixos/README.md)                   | the whole setup in a NixOS configuration: the user, NATS, MPD and beets |
| [home-manager](modules/home-manager/README.md)     | runs it all for a user; MPD, beets and NATS set up by you |
| [features](features/README.md)             | how the whole system behaves, as scenarios       |

## Documentation

| Document                                   | For                                              |
|--------------------------------------------|--------------------------------------------------|
| [Setup](docs/setup.md)                     | getting it running on NixOS, step by step, and day to day |
| [Architecture](docs/architecture.md)       | who accesses what, one action end to end, the rules the parts keep |
| [Operations](docs/operations.md)             | checking on it, what to do when something's off, backups |
| [Events](docs/events.md)                   | every event, in one place: what there is to analyse |
| [Development](docs/development.md)         | the dev shell, running it locally, tests, how changes are made |

Each component's README is its specification.

## License

Rotation FM is free software under the GNU General Public License, version 3
or (at your option) any later version: see [`LICENSE`](LICENSE). Use it, build
it on your own hardware, change it and share it; if you distribute it, changed
or not, its source goes with it under the same license.

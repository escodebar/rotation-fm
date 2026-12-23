# Music Library

Contains all the available albums and the location of said albums. Provides the
library to `music-daemon`.

The library is managed with [beets](https://beets.io): it tags albums
(MusicBrainz) and files them into the music directory. MPD indexes that same
directory, and the
[playlist generator](../playlist-generator/README.md) reads albums from beets.

## Adding music

Copy albums (one folder per album) into one of the incoming folders, then tell
the DJ to look for them: `dj import`, or `/import` in the
[Telegram bot](../clients/telegram-bot/README.md).

- Albums beets matches confidently on MusicBrainz are imported: tagged, filed
  into the music directory, and MPD is told to rescan.
- The others are skipped and stay in the incoming folder, waiting for a
  decision along with beets' suggestions. The Telegram bot, if it runs, asks
  about each of them; otherwise `dj pending` lists them and `dj resolve`
  decides:

```bash
dj pending                          # albums waiting, with numbered suggestions
dj resolve <id> --release <release-id>   # import as this release
dj resolve <id> --as-is             # import with the files' own tags
dj resolve <id> --skip              # leave it, stop asking
```

Albums already in the library (same album artist and album) are not imported
again; they are reported and stay in the incoming folder.

Each incoming folder is imported once: adding more albums to it later only
imports the new ones. `beet import <folder>` still works for anything else.

## Configuration

| Environment variable     | Meaning                                                    |
|--------------------------|------------------------------------------------------------|
| `MUSIC_LIBRARY_INCOMING` | Incoming folders separated by `:`; append `=move` to move the files into the library instead of copying them, e.g. `~/Incoming=move:/mnt/music` |
| `MUSIC_LIBRARY_STATE`    | Where pending albums are kept (default `~/.local/share/oldaq-music/music-library`) |
| `BEETSDIR`               | beets' own configuration folder (default `~/.config/beets`) |

## Setup

Copy [`config.yaml`](config.yaml) to `~/.config/beets/config.yaml` and adjust
it. Its `directory` must be MPD's `music_directory`: tracks are matched
between the two by their path relative to it (or by MusicBrainz track id when
tagged).

Don't move files around after importing: for MPD a moved file is a new one.


# Music Library

Contains all the available albums and the location of said albums. Provides the
library to `music-daemon`.

The library is managed with [beets](https://beets.io): it tags albums
(MusicBrainz), files them into the music directory and records when each album
was added. MPD indexes that same directory, and the
[playlist generator](../playlist-generator/README.md) reads albums from beets.

## Adding music

```bash
beet import ~/Downloads/some-album/
```

beets looks the album up on MusicBrainz, fixes the tags, moves the files into
the music directory, and tells MPD to rescan.

## Setup

Copy [`config.yaml`](config.yaml) to `~/.config/beets/config.yaml` and adjust
it. Its `directory` must be MPD's `music_directory`: tracks are matched
between the two by their path relative to it (or by MusicBrainz track id when
tagged).

Don't move files around after importing: for MPD a moved file is a new one.


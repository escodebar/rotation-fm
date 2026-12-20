# Server

The music server is [MPD](https://www.musicpd.org/). It owns the music library,
plays the audio, and holds the generated playlists.

- **Library:** MPD indexes the music directory. Albums are identified by their
  tags (MusicBrainz album id, else album artist + album).
- **Playback:** every client (`mpc`, ncmpcpp, phone apps) only remote-controls
  MPD, so recording playback at the server catches everything, whichever
  client is used.
- **Playlists:** the generated smart playlists are saved as MPD *stored
  playlists*, so they appear in every client.

## Setup

[`mpd.conf`](mpd.conf) is an example configuration; adjust the paths and the
audio output. The other components reach MPD through `MPD_HOST` and
`MPD_PORT`, like `mpc` does.

MPD 0.24 or newer is recommended: it records when files were added to the
library, which To Discover and To Refurbish rely on. Older versions work too,
using the files' modification time instead.

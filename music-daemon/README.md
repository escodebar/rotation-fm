# Music Daemon

The music server is [MPD](https://www.musicpd.org/). It owns the music library,
plays the audio, and holds the generated playlists.

- **Library:** MPD indexes the music directory. Albums are identified by their
  tags (MusicBrainz album id, else album artist + album).
- **Playback:** every client (`mpc`, ncmpcpp, phone apps) only remote-controls
  MPD, so recording playback at the server catches everything, whichever
  client is used.
- **Playlists:** the [playlist generator](../playlist-generator/README.md)
  writes `.m3u` files into MPD's `playlist_directory`, so they appear in every
  client.

## Setup

[`mpd.conf`](mpd.conf) is an example configuration; adjust the paths and the
audio output. The other components reach MPD through `MPD_HOST` and
`MPD_PORT`, like `mpc` does.

Its `music_directory` is the [music library](../music-library/README.md)'s
directory, and its `playlist_directory` is where the playlist generator writes
(`PLAYLISTS_DIR`).

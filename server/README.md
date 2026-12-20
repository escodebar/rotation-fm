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

This folder will hold the MPD configuration (`mpd.conf`) and how to deploy it.

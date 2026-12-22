# Clients

Any MPD client works (`mpc`, ncmpcpp, a phone app). Nothing in this project
depends on the client: playback is recorded at the music daemon, and the smart
playlists show up in every client as MPD playlists.

- [dj](dj/README.md): play the smart playlists album by album from the
  command line.
- [telegram-bot](telegram-bot/README.md): the same from your phone, through
  Telegram.

# Features

How the whole system behaves, as scenarios in Gherkin. Each scenario starts
a fresh Rotation FM: MPD (with silent output), the listening history, the
listening tracker, beets, `smart-playlists`, `dj`, and the Telegram bot
against a stand-in Telegram server. Albums are tiny FLAC files of silence
that really play, so the tracker counts real listening time. Only listening
from past days ("heard ... 10 days ago") is written straight into the
listening history.

| Feature                                    | About                          |
|--------------------------------------------|--------------------------------|
| [listening](listening.feature)             | what counts as played          |
| [playlists](playlists.feature)             | the most played albums         |
| [queue](queue.feature)                     | playing an album next          |
| [skip](skip.feature)                       | moving on to the next album    |
| [telegram](telegram.feature)               | the bot, and who it answers    |
| [player](player.feature)                   | the player in Telegram         |

Run them in the dev shell (about two minutes):

```bash
pytest features
```

`nix flake check` runs them too. The sentences are implemented in
[`conftest.py`](conftest.py); [`system.py`](system.py) starts the system.

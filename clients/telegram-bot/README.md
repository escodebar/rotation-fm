# Telegram Bot

Control the music from your phone: the same as [dj](../dj/README.md), through
Telegram. Every action runs `dj`, so it behaves exactly the same.

| Message              | Does                                                     |
|----------------------|----------------------------------------------------------|
| `/play <playlist>`   | `dj play <playlist>`                                     |
| `/shuffle <playlist>`| `dj play <playlist> --shuffle`                           |
| `/play`, `/shuffle`  | shows a button per playlist                              |
| `/skip`              | `dj skip`                                                |
| `/queue <album>`     | `dj queue <album>`                                       |
| `/import`            | `dj import`                                              |

The bot replies with what dj printed.

## Albums it can't place

When an import skips albums (no confident match), the bot asks about each one,
also when the import was started from the terminal. The question lists beets'
suggestions as buttons (five at a time, with "More suggestions"), plus "Import
as tagged" and "Skip". Tapping a suggestion imports the album as exactly that
release.

## Setup

1. In Telegram, talk to [@BotFather](https://t.me/BotFather): `/newbot`,
   choose a name. It gives you a token.
2. Start the bot with the token (see below) and send it any message. It
   answers with your user id, and does nothing else for unknown users.
3. Restart it with your id in `TELEGRAM_ALLOWED_USERS`.

```bash
TELEGRAM_BOT_TOKEN_FILE=~/.config/rotation-fm/telegram-token TELEGRAM_ALLOWED_USERS=123456789 telegram-bot
```

Run it on the computer that runs MPD, with the same environment as dj
(`MPD_HOST`, `PLAYLISTS_DIR`, ...). It asks Telegram for new messages (long
polling), so it needs no open port or public address.

Keep the token secret: anyone with it can impersonate the bot. Only the
allowed users can make it do anything.

## Configuration

| Environment variable     | Default                                       |
|--------------------------|-----------------------------------------------|
| `TELEGRAM_BOT_TOKEN_FILE`| file holding the token (or `TELEGRAM_BOT_TOKEN`) |
| `TELEGRAM_ALLOWED_USERS` | none: user ids, separated by commas or spaces |
| `TELEGRAM_ALLOWED_USERS_FILE` | file with more user ids, to keep them out of your configuration |
| `TELEGRAM_API_URL`       | `https://api.telegram.org`                    |

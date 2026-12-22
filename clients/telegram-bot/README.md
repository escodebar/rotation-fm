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

The bot replies with what dj printed.

## Setup

1. In Telegram, talk to [@BotFather](https://t.me/BotFather): `/newbot`,
   choose a name. It gives you a token.
2. Start the bot with the token (see below) and send it any message. It
   answers with your user id, and does nothing else for unknown users.
3. Restart it with your id in `TELEGRAM_ALLOWED_USERS`.

```bash
TELEGRAM_BOT_TOKEN=... TELEGRAM_ALLOWED_USERS=123456789 telegram-bot
```

Run it on the computer that runs MPD, with the same environment as dj
(`MPD_HOST`, `PLAYLISTS_DIR`, ...). It asks Telegram for new messages (long
polling), so it needs no open port or public address.

Keep the token secret: anyone with it can impersonate the bot. Only the
allowed users can make it do anything.

## Configuration

| Environment variable     | Default                                       |
|--------------------------|-----------------------------------------------|
| `TELEGRAM_BOT_TOKEN`     | required                                      |
| `TELEGRAM_ALLOWED_USERS` | none: user ids, separated by commas or spaces |
| `TELEGRAM_API_URL`       | `https://api.telegram.org`                    |

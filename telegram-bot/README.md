# Telegram Bot

Control the music from your phone: the same as [dj](../dj/README.md) and the
[librarian](../librarian/README.md), through Telegram. Every action runs
`dj` or `librarian`, so it behaves exactly the same.

## The player

`/start` shows the player: one message with the album's cover, what's
playing, and buttons to control it.

```
[ the cover of Love Letters ]
▶ Metronomy - Love Letters
Next: Metronomy - Summer 08

[ ⏭ Skip ]  [ 💿 Albums ]  [ 📋 Playlists ]
[🟩][🟩][🟩][🟩][⬜][⬜][⬜][⬜]
```

The last row is the volume: eight levels, the quietest on the left, the
loudest on the right. Tapping one sets it (`dj volume`); the levels up to the
current one are green. The row only appears when MPD can change the volume:
with `mixer_type "none"` in MPD's output, the volume is the amplifier's.

The levels are spaced evenly in MPD's volume, 0% to 100%. When MPD turns the
sound card's own control (its ALSA mixer, the default for ALSA outputs), set
`TELEGRAM_VOLUME_RANGE` to that control's range in dB (`amixer -c <card> sget
<control>` at 0% shows it, e.g. `-42.00dB`: 42). The levels are then spaced
evenly in dB, which sounds like even steps, and land exactly on the control's
own steps when it has eight of them.

The player updates itself when the album changes, or when the music is
paused, resumed or stopped (not on every track). The cover comes from MPD
(`dj cover`): a cover image in the album's folder, or one embedded in its
files. When there is none, or nothing plays, the player shows a plain square.
beets' `fetchart` plugin puts a `cover.jpg` in each album's folder as it
imports; `beet fetchart` does it for albums imported before. Everyone allowed has their
own player; `/start` again moves it to the bottom of the chat. After the bot
restarts, `/start` brings it back.

Tapping through the player edits that same message instead of sending new
ones, so the chat stays clean; the cover stays while you browse. "◀ Back" leads back up, to the player in the end.

- **💿 Albums:** the artists, ten per page with "◀ Previous" and "Next ▶".
  Tapping an artist shows their albums; tapping an album shows what to do
  with it:

  ```
  Metronomy - Love Letters
  [ ▶ Play now ]  [ ⏭ Play next ]
  [ 🩺 Check ]  [ ◀ Back ]
  ```

  "Play now" is `dj queue --now`, "Play next" is `dj queue`. "🩺 Check" is
  `librarian check`: for when something didn't play right. An album that
  doesn't play to the end is removed from the library, and the player says why.
- **📋 Playlists:** a button per playlist. Tapping one regenerates it (`dj
  show`) and lists its albums, the first ten of a long one:

  ```
  Top 10: 3 albums
  1. Metronomy - Love Letters
  2. Metronomy - Summer 08
  3. Metronomy - The English Riviera
  [ ▶ Play ]  [ 🔀 Shuffle ]  [ ◀ Back ]
  ```

## Commands

The commands do the same without the player, for when you know what you want.

| Message              | Does                                                     |
|----------------------|----------------------------------------------------------|
| `/play <playlist>`   | `dj play <playlist>`                                     |
| `/shuffle <playlist>`| `dj play <playlist> --shuffle`                           |
| `/play`, `/shuffle`  | shows a button per playlist                              |
| `/skip`              | `dj skip`                                                |
| `/queue <album>`     | `dj queue <album>`                                       |
| `/import`            | `librarian import`                                       |
| `/start`             | shows the player                                         |

The bot replies with what dj printed.

## Albums it can't place

When an import skips albums (no confident match), the bot asks about each one.
It asks only whoever sent `/import`; nobody else is bothered with it. When the
import was started from the terminal, it can't tell who that was, so it asks
everyone allowed. The question lists beets'
suggestions as buttons (five at a time, with "More suggestions"), plus "Import
as tagged" and "Skip". Tapping a suggestion imports the album as exactly that
release.

The librarian checks every album it imports; the import report, or the
answered question, says which ones it removed because a track doesn't play to
the end or is missing.

## Setup

1. In Telegram, talk to [@BotFather](https://t.me/BotFather): `/newbot`,
   choose a name. It gives you a token.
2. Start the bot with the token (see below) and send it any message. It
   answers with your user id, and does nothing else for unknown users.
3. Restart it with your id in `TELEGRAM_ALLOWED_USERS`.

```bash
TELEGRAM_BOT_TOKEN_FILE=~/.config/rotation-fm/telegram-token TELEGRAM_ALLOWED_USERS=123456789 telegram-bot
```

Run it on the computer that runs MPD, with the same environment as dj and the
librarian (`MPD_HOST`, `PLAYLISTS_DIR`, `LIBRARIAN_INCOMING`, ...). It asks Telegram for new messages (long
polling), so it needs no open port or public address.

Keep the token secret: anyone with it can impersonate the bot. Only the
allowed users can make it do anything.

## Configuration

| Environment variable     | Default                                       |
|--------------------------|-----------------------------------------------|
| `TELEGRAM_BOT_TOKEN_FILE`| file holding the token (or `TELEGRAM_BOT_TOKEN`) |
| `TELEGRAM_ALLOWED_USERS` | none: user ids, separated by commas or spaces |
| `TELEGRAM_ALLOWED_USERS_FILE` | file with more user ids, to keep them out of your configuration |
| `TELEGRAM_VOLUME_RANGE`  | none: the range of the sound card's volume control in dB (see [the player](#the-player)) |
| `TELEGRAM_API_URL`       | `https://api.telegram.org`                    |

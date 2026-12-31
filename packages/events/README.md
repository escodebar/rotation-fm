# Events

Every application says what happened, and doesn't care who listens: it
publishes events to [NATS](https://nats.io), which keeps them all in one
stream, only ever added to. The MPD tracker publishes what MPD played,
dj what it was asked to do, the bot who pressed what, and so on. The curator
reads the stream back to count plays and skips. Later, the analyst reads it
all to learn from it (which albums suit a Friday night, which never a
Tuesday).

```
 dj ──────────────┐
 telegram-bot ────┤  publish (MQTT)       ┌──────────────────────┐  replay (NATS)
 librarian ───────┼─────────────────────▶ │ NATS                 │ ─────────────▶ curator
 curator ─────────┤  rotation-fm/dj/...   │ stream ROTATION_FM   │ ─────────────▶ (later) the analyst
 mpd-tracker┘                       │ (JetStream, on disk) │  live: nats sub 'rotation-fm.>'
                                          └──────────────────────┘
```

The code to publish and read lives here, shared. NATS is not part of
Rotation FM: it runs on your machine like MPD does (see the
[home-manager module](../../modules/home-manager/README.md#nats) for setting it up on
NixOS).

## An event

Each event is a JSON object, published with MQTT to the topic
`rotation-fm/<app>/<kind>` (spaces in the kind become dashes:
`rotation-fm/dj/set-volume`). NATS sees the topic as the subject
`rotation-fm.<app>.<kind>`.

| Field        | Example                                     |
|--------------|---------------------------------------------|
| `time`       | `2026-12-26T21:14:03.250Z`: when, in UTC, to the millisecond |
| `utc_offset` | `60`: minutes ahead of UTC where it happened, so "Friday night" stays Friday night across daylight saving time |
| `app`        | `dj`                                        |
| `kind`       | `skipped`                                   |
| `result`     | `done`, or what went wrong: `nothing is playing` |
| `who`        | `telegram:123456789`, `user:rotation-fm`, `mpd`: a stable id |
| `who_name`   | `Ana (@ana)`: their name at the time        |
| `via`        | `terminal`, `telegram`, `mpd`               |
| `details`    | the album, the playlist, the volume …       |

The time is when it happened, not when it reached NATS: an event that had to
wait (see below) keeps its time.

Albums are described by artist, title, MusicBrainz album id (when the files
have one) and the path of one of their files, so they can be matched even
after a re-import.

Each application records what happened in it, as it saw it. Several record
the same action (in the bot, someone pressed skip; dj skipped; MPD started the
next album). Comparing them is left to whoever analyses the data later, not
to the applications.

## Never in the way

Recording is optional. When NATS can't be reached, an application keeps the
event in `$<APP>_STATE/unsent.jsonl` (the bot's prefix is `TELEGRAM`), prints
one warning (`<app>: warning: could not record ...`) and carries on: its
answer and exit status are the same as without it. The next time it records
something, it sends what waited first, oldest first. `<APP>_EVENTS=off`
(e.g. `DJ_EVENTS=off`) switches recording off.

## Who

Without being told otherwise, the one acting is the user running the
application, through the terminal. An application acting for many people
(the bot) says who with each event. An application that runs another passes
on who's acting: `<APP>_WHO`, `<APP>_WHO_NAME` and `<APP>_VIA` (the bot sets
`DJ_WHO=telegram:<id>`, `DJ_WHO_NAME` and `DJ_VIA=telegram` when it runs dj).
The MPD tracker records what MPD did, which doesn't say who: `who` and
`via` are `mpd`.

## The stream

`ROTATION_FM`, holding the subjects `rotation-fm.>`, on disk, kept forever.
NATS stores only what's published while the stream exists: an event published
before, while NATS is already up, is acknowledged and lost. So the stream is
made before anything else starts:

```bash
rotation-fm-events setup              # make the stream, if it's not there yet
rotation-fm-events setup --wait 120   # ... waiting up to 2 minutes for NATS to answer
```

The home-manager module runs it with `--wait` before the other services, which
start only once it's done. Should NATS not answer in time, they start anyway:
their events wait until NATS is back (see above), and the module tries to make
the stream again. To watch the
events as they happen, or look back (with the [`nats`](https://github.com/nats-io/natscli)
command):

```bash
nats sub 'rotation-fm.>'                  # live
nats stream view ROTATION_FM              # everything so far
nats sub 'rotation-fm.dj.>' --all         # all of dj's
```

When NATS asks for a user, add `--user rotation-fm --password …`.

## Moving from the databases

Before the stream, each application kept its own SQLite database, and the
listening history its own service. Import them once; importing again skips
the events already in the stream:

```bash
rotation-fm-events import mpd-tracker ~/.local/share/rotation-fm/listening-history.db
rotation-fm-events import dj ~/.local/share/rotation-fm/dj/events.sqlite
rotation-fm-events import telegram-bot ~/.local/share/rotation-fm/telegram-bot/events.sqlite
rotation-fm-events import librarian ~/.local/share/rotation-fm/librarian/events.sqlite
rotation-fm-events import curator ~/.local/share/rotation-fm/curator/events.sqlite
```

The listening history's events get the MPD tracker's names (`start` becomes
`started`, ...); those from before it kept the local offset get
`utc_offset` `null`. The databases can be deleted afterwards.

## Renaming an application, or a kind

The listening tracker became the MPD tracker (`mpd-tracker`), and its events
were then named in the past tense, like everyone else's (`start` became
`started`). The events from before keep their old names; move them once,
after the new version is running. A whole application:

```bash
sudo -iu rotation-fm rotation-fm-events rename listening-tracker mpd-tracker
```

```
listening-tracker → mpd-tracker: 5321 events moved, 0 already there, 0 unsent
```

Or one kind of an application's events, `<app>/<kind>`:

```bash
sudo -iu rotation-fm rotation-fm-events rename mpd-tracker/start mpd-tracker/started
```

The MPD tracker's, all at once:

```bash
for kinds in start:started finish:finished interrupt:interrupted pause:paused \
             resume:resumed seek:jumped "volume:changed volume"; do
  sudo -iu rotation-fm rotation-fm-events rename "mpd-tracker/${kinds%%:*}" "mpd-tracker/${kinds#*:}"
done
```

Each event is published again under the new name, as it was (its time, who,
details), then deleted under the old one: the one time the stream loses
anything. Its events still waiting to be sent (in
`~/.local/share/rotation-fm/<app>`) are sent under the new name too, and
leave the folder; the folder goes once it's empty. Nothing is deleted unless
all of them are there under the new name. Running it again moves nothing.
The curator reads only `mpd-tracker`'s `started`, `finished` and
`interrupted`: until then, its playlists miss the plays from before.

This command is short-lived: it goes once the machines have moved.

## Configuration

| Environment variable                | Default                    |
|-------------------------------------|----------------------------|
| `ROTATION_FM_MQTT`                  | `mqtt://localhost:1883`: where events are published |
| `ROTATION_FM_NATS`                  | `nats://localhost:4222`: where they're read back |
| `ROTATION_FM_EVENTS_USER`           | none: NATS's user, if it asks for one |
| `ROTATION_FM_EVENTS_PASSWORD_FILE`  | none: file holding that user's password. Read at run time |
| `<APP>_STATE`                       | `~/.local/share/rotation-fm/<app>`: where unsent events wait |
| `<APP>_EVENTS`                      | on; `off` records nothing  |

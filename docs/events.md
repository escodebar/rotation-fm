# Events

Every event any part of Rotation FM publishes, in one place: what's there to
analyse. The format, the stream and how events wait while NATS is away are
in [events](../packages/events/README.md); each component's README is the
specification of its own events and has the details. When the two disagree,
the component's README wins.

## Reading them

Each event is published to the subject `rotation-fm.<app>.<kind>` (spaces in
the kind become dashes) and kept forever in the stream `ROTATION_FM`.

```bash
nats sub 'rotation-fm.>'                          # live
nats stream view ROTATION_FM                      # everything so far
nats sub 'rotation-fm.mpd-tracker.>' --all       # all of one app's
```

Every event has `time` (UTC), `utc_offset`, `app`, `kind`, `result` (`done`,
or what went wrong), `who`, `who_name`, `via` and `details`. Albums in the
details carry artist, title, MusicBrainz album id and one file's path.

## What happened to the music

From the [MPD tracker](../packages/mpd-tracker/README.md), following MPD:
whatever played it, `who` and `via` are `mpd`. These are the raw listening;
the [curator](../packages/curator/README.md#definitions) works out album plays and
skips from them.

Each track event carries the `file`, its `musicbrainz_trackid`, how long it
was `listened` and its `duration` (seconds); the album is the file's, in the
library.

| Kind        | When                                   | Also                            |
|-------------|----------------------------------------|---------------------------------|
| `started`     | a track starts playing               |                                 |
| `finished`    | a track played to its end            |                                 |
| `interrupted` | a track stopped before its end       | how far it got; `reason`: `another track`, `stopped`, `MPD went away` |
| `paused`      | paused                               | `position` (seconds)            |
| `resumed`     | playing again                        | `position`, `paused` (seconds)  |
| `jumped`      | jumped within the track              | `from`, `to`                    |
| `changed volume` | the volume changed, by anyone     | `from`, `to` (percent)          |
| `lost MPD`, `found MPD` | MPD went away, came back (also at start) | between them nothing was recorded |

## What played through AirPlay

From the [AirPlay tracker](../packages/airplay-tracker/README.md), when the
machine is an [AirPlay speaker](airplay.md): `via` `airplay`, `who`
`airplay:<device id>` and `who_name` its name (AirPlay 2; AirPlay 1 sends
only an id, and no name). The details are what
the app sent (`title`, `artist`, `album`, `genre`), not a file. The curator
doesn't read them.

| Kind      | When                                   | Also                               |
|-----------|----------------------------------------|------------------------------------|
| `started` | a song starts playing                  |                                    |
| `ended`   | a song stops playing, ended or skipped | `listened` (seconds); `reason`: `another song`, `stopped` |
| `paused`  | paused                                 |                                    |
| `resumed` | playing again                          | `paused` (seconds)                 |

## What people asked for

From [dj](../packages/dj/README.md#what-it-records), whoever runs it: the terminal, or
the bot on someone's behalf (`via: telegram`).

| Kind         | Details                                                  |
|--------------|----------------------------------------------------------|
| `played`     | the playlist, shuffled or not, how many albums, the first |
| `queued`     | the album, `now` or `next`                               |
| `skipped`    | the album skipped, and the one after it                  |
| `set volume` | from, to, and the change asked for                       |

From the [Telegram bot](../packages/telegram-bot/README.md#what-it-records): who
(Telegram id and name) and their role (`admin`, `guest`, `stranger`).

| Kind               | Details                                              |
|--------------------|------------------------------------------------------|
| `pressed`          | a button that runs dj, and what was asked            |
| `opened player`    | `/player` or `/start`                                |
| `browsed`          | what was looked at: the library, the albums (and in which order), an artist, an album, the playlists, a playlist, the albums waiting |
| `highlighted`      | the track playing, and its album                     |
| `asked to join`, `let in`, `turned away`, `removed guest`, `forgot refusal` | guests coming and going |
| `not allowed`      | a guest tried something only admins may do           |
| `imported`, `tidied`, `answered`, `checked` | library buttons, and the librarian's report |

## What happened to the library

From the [librarian](../packages/librarian/README.md#what-it-records), one event per
album: `imported` (and how it was matched), `put on hold`, `left out`,
`already there`, `import failed`, `checked`, `removed` (after import, on
request, or tidying up), `deleted` (a folder no album knew).

## The playlists

From the [curator](../packages/curator/README.md#what-it-records): `generated`, for each
playlist it makes, with its albums in order and their ranks. Over time, every
album's chart history: when it entered the Top 10, how long it stayed a
Flavor of the Month.

## The same action, several times

One tap on ⏭ in Telegram shows up three times, each as its app saw it:

| App               | Kind        | Says                                   |
|-------------------|-------------|----------------------------------------|
| telegram-bot      | `pressed`   | Ana pressed skip                       |
| dj                | `skipped`   | dj skipped Love Letters, for Ana, via telegram |
| mpd-tracker | `interrupted`, `started` | MPD stopped one track and started the next |

That's on purpose: whether a press reached dj, and whether dj reached MPD, is
in the comparison. Matching them up is the analysis's job.

## Privacy

Events hold Telegram ids and names, phones' names, and who listened to what,
when. They stay
on the machine: NATS listens on `127.0.0.1` only, with a password, and the
unsent events wait in folders only Rotation FM's user can read.

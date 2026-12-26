# Events

Each application keeps a log of what it did: its own small database of
events, only ever added to. The code to write them lives here, shared; the
databases don't. dj has its own, the Telegram bot will have its own, and so
on. Later, the analyst reads them all, to learn from them (which albums suit a
Friday night, which never a Tuesday).

## An event

| Field        | Example                                     |
|--------------|---------------------------------------------|
| `time`       | `2026-12-26T21:14:03Z`: when, in UTC        |
| `utc_offset` | `60`: minutes ahead of UTC where it happened, so "Friday night" stays Friday night across daylight saving time |
| `kind`       | `skipped`                                   |
| `result`     | `done`, or what went wrong: `nothing is playing` |
| `who`        | `telegram:123456789`, `user:rotation-fm`: a stable id |
| `who_name`   | `Ana (@ana)`: their name at the time        |
| `via`        | `terminal`, `telegram`                      |
| `details`    | JSON: the album, the playlist, the volume … |

Albums are described by artist, title, MusicBrainz album id (when the files
have one) and the path of one of their files, so they can be matched across
databases even after a re-import.

Each application records what happened in it, as it saw it. Several record
the same action (in the bot, someone pressed skip; dj skipped; MPD started the
next album). Comparing them is left to whoever analyses the data later, not
to the applications.

## Never in the way

Recording is optional. When an application can't open or write its database,
it prints one warning (`<app>: warning: could not record ...`) and carries on:
its answer and exit status are the same as without it. `<APP>_EVENTS=off`
(e.g. `DJ_EVENTS=off`) switches recording off.

## Where

`$<APP>_STATE/events.sqlite` (the bot's prefix is `TELEGRAM`), by default
`~/.local/share/rotation-fm/<app>/events.sqlite`, readable only by the user
running the application. SQLite: `sqlite3 events.sqlite 'select * from events'`.

## Who

Without being told otherwise, the one acting is the user running the
application, through the terminal. An application acting for many people
(the bot) says who with each event. An application that runs another passes
on who's acting: `<APP>_WHO`, `<APP>_WHO_NAME` and `<APP>_VIA` (the bot sets
`DJ_WHO=telegram:<id>`, `DJ_WHO_NAME` and `DJ_VIA=telegram` when it runs dj).

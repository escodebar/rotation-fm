# Architecture

Rotation FM is a handful of small programs around two shared things: **MPD**,
which plays the music, and **NATS**, which keeps one stream of everything that
happened. Each program does one job, talks to the others only through MPD, the
library and the stream, and never opens another's storage.

The diagrams are [Mermaid](https://mermaid.js.org): GitHub draws them; in a
text editor, the arrows read the same.

## Who accesses what

What each part reaches, and how. Solid arrows change something; dotted arrows
only read.

```mermaid
flowchart TB
    subgraph people["You and your guests"]
        phone["📱 Telegram app"]
        terminal["🖥 terminal<br/>dj, librarian, curator"]
        clients["MPD clients<br/>mpc, ncmpcpp, phone apps"]
        finder["💻 file manager<br/>Finder, Explorer"]
        airplay["📱 AirPlay<br/>iPhone, Mac"]
    end

    telegram(["Telegram Bot API"])
    musicbrainz(["MusicBrainz"])

    subgraph user["The rotation-fm user (home-manager)"]
        bot["telegram-bot<br/>(service)"]
        tracker["mpd-tracker<br/>(service)"]
        airtracker["airplay-tracker<br/>(service, optional)"]
        dj["dj"]
        curator["curator"]
        librarian["librarian"]
    end

    subgraph system["The machine (NixOS)"]
        mpd["MPD"]
        nats[("NATS JetStream<br/>stream ROTATION_FM")]
        card["sound card<br/>(ALSA)"]
        samba["Samba<br/>(the share, optional)"]
        sps["shairport-sync<br/>(AirPlay, optional)"]
    end

    subgraph library["The library"]
        music[("music directory<br/>one folder per album")]
        beets[("beets database")]
    end

    incoming[("incoming folders")]
    playlists[("playlists directory<br/>.m3u")]

    phone -- messages --> telegram
    bot -. "polls (HTTPS)" .-> telegram
    bot -- runs --> dj
    bot -- runs --> librarian
    bot -. runs .-> curator
    terminal --> dj
    terminal --> librarian
    terminal --> curator
    clients -- "MPD protocol" --> mpd
    finder -- "SMB: drops albums" --> samba
    samba -- "writes into" --> incoming
    airplay -- "AirPlay" --> sps
    sps -- plays --> card
    sps -- "pauses" --> mpd
    sps -- "what's playing<br/>(MQTT, airplay/…)" --> nats
    airtracker -. "listens (airplay.>)" .-> nats

    dj -- "queue, play, skip, volume" --> mpd
    dj -- "runs: regenerate a playlist" --> curator
    tracker -. "follows (idle)" .-> mpd
    mpd -. reads .-> music
    mpd -. reads .-> playlists
    mpd -- plays --> card

    curator -. reads .-> beets
    curator -. "replays the events" .-> nats
    curator -- writes --> playlists

    librarian -- "beet import, remove" --> beets
    librarian -- "files, deletes" --> music
    librarian -- "copies or moves from" --> incoming
    librarian -. "matches albums" .-> musicbrainz
    librarian -- "rescan" --> mpd
```

Every program also publishes what it did to NATS. That's a second picture,
so the first stays readable:

```mermaid
flowchart LR
    tracker["mpd-tracker<br/>started, finished, interrupted, ..."]
    airtracker["airplay-tracker<br/>started, ended, paused, resumed"]
    dj["dj<br/>played, queued, skipped, ..."]
    curator["curator<br/>generated"]
    librarian["librarian<br/>imported, removed, put on hold, ..."]
    bot["telegram-bot<br/>pressed, browsed, let in, ..."]
    setup["rotation-fm-events setup<br/>(once, at start)"]

    nats[("NATS JetStream<br/>stream ROTATION_FM<br/>kept forever")]

    tracker -- MQTT --> nats
    airtracker -- MQTT --> nats
    dj -- MQTT --> nats
    curator -- MQTT --> nats
    librarian -- MQTT --> nats
    bot -- MQTT --> nats
    setup -- "makes the stream" --> nats
    nats -. "the tracker's events<br/>(NATS, replayed)" .-> curator
```

Only the curator reads the stream today: it counts plays and skips from the
tracker's events. The rest is there for later analysis. See
[events](../packages/events/README.md) for the format.

## Who reads and writes what

| Part              | MPD                    | Library (music, beets) | Incoming | Playlists | NATS                   | Telegram | Its own files |
|-------------------|------------------------|------------------------|----------|-----------|------------------------|----------|---------------|
| MPD               | —                      | reads the music        | —        | reads     | —                      | —        | its database and state |
| mpd-tracker       | follows                | —                      | —        | —         | publishes              | —        | unsent events |
| airplay-tracker   | —                      | —                      | —        | —         | listens to `airplay.>`, publishes | — | unsent events |
| dj                | controls               | —                      | —        | — (MPD loads them) | publishes     | —        | unsent events |
| curator           | —                      | reads beets            | —        | writes    | reads, publishes       | —        | unsent events |
| librarian         | tells it to rescan     | **changes** (through beets) | reads (moves with `=move`) | — | publishes | —   | pending albums, unsent events |
| telegram-bot      | through dj             | through the librarian  | —        | —         | publishes              | polls    | guests, unsent events |
| rotation-fm-events| —                      | —                      | —        | —         | makes the stream       | —        | —             |
| shairport-sync    | pauses it              | —                      | —        | —         | publishes `airplay.>`, not kept | — | —         |

"Its own files" are under `~/.local/share/rotation-fm/<app>` (each app's
`*_STATE` variable): unsent events wait there while NATS is away, and are sent
first the next time. Folders `0700`, files `0600`: they say who listened to
what.

Secrets come from files (sops-nix), never from the Nix store: the bot reads
its token and its admins; every app reads the NATS password
(`ROTATION_FM_EVENTS_PASSWORD_FILE`); shairport-sync's configuration gets it
from a sops-nix template.

## One action, end to end

### "▶ Play now" in Telegram

```mermaid
sequenceDiagram
    actor You
    participant T as Telegram
    participant B as telegram-bot
    participant D as dj
    participant M as MPD
    participant L as mpd-tracker
    participant N as NATS

    You->>T: tap ▶ Play now
    B->>T: polls, gets the tap
    B->>N: pressed (who: you, via telegram)
    B->>D: dj queue "Love Letters" --now (DJ_WHO=telegram:<you>)
    D->>M: add the album, play it
    D->>N: queued (who: you, via telegram)
    D-->>B: "Playing Metronomy - Love Letters"
    B->>T: the player says so
    M-->>L: the track changed (idle)
    L->>N: start, then finish or interrupt (who: mpd)
    M-->>B: (through dj status --follow) the player follows the music
```

The play itself is recorded at MPD, by the tracker, whoever started it: the
bot, dj in a terminal, or any MPD client.

### 📥 Import

```mermaid
sequenceDiagram
    actor You
    participant B as telegram-bot
    participant Li as librarian
    participant Be as beets
    participant MB as MusicBrainz
    participant M as MPD
    participant N as NATS

    You->>B: tap 📥 Import
    B->>Li: librarian import --json (LIBRARIAN_WHO=telegram:<you>)
    Li->>Be: beet import (each incoming folder)
    Be->>MB: which release is it?
    Be-->>Li: imported, or skipped (not sure)
    Be->>M: rescan (mpdupdate)
    Li->>Li: check each new album plays to the end
    Li->>N: imported, put on hold, removed, ...
    Li-->>B: the report
    B->>You: "Imported 2 album(s)." and how many it can't place
    B->>You: a question for each album on hold
```

## Rules the parts keep

- **Playback is recorded at MPD**, never in a client: any client can play, and
  it counts.
- **The library is data; the librarian is the only one that changes it.** The
  others only read it: dj through MPD, the curator through beets' database.
  dj plays; it doesn't import.
- **No app opens another's storage.** They meet in MPD, the library and the
  event stream.
- **Events are only ever added.** NATS keeps them in one stream; readers replay
  it. The tracker publishes raw track events; album plays and skips are worked
  out when the curator reads them, from the definitions in
  [curator](../packages/curator/README.md#definitions).
- **Recording is optional.** Every app works the same when NATS can't be
  reached: events wait in its own folder and are sent later.
- **Events say who acted, through what, and whether it worked.** Several apps
  recording the same action is fine: comparing them is the analysis's job.
- **NATS and MPD are the machine's.** They're set up in the NixOS
  configuration (by the NixOS module, or by you); the home-manager module only
  reads their settings and makes the stream.

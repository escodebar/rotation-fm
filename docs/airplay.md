# AirPlay

The machine can also be an AirPlay speaker: an iPhone, iPad or Mac plays to
it from any app (Apple Music, Spotify, a podcast) through the same sound
card as MPD. What the app says is playing (title, artist, album) is recorded
like MPD's plays, by the [AirPlay tracker](../packages/airplay-tracker/README.md).

```mermaid
flowchart LR
    phone["📱 iPhone, Mac"]
    subgraph machine["The machine"]
        sps["shairport-sync<br/>(AirPlay receiver)"]
        mpd["MPD"]
        card["sound card"]
        nats[("NATS")]
        tracker["airplay-tracker"]
    end
    phone -- "AirPlay: sound,<br/>title, artist, album" --> sps
    sps -- plays --> card
    mpd -- plays --> card
    sps -- "before playing: pause" --> mpd
    sps -- "MQTT: airplay/…<br/>(not kept)" --> nats
    nats -. "airplay.>" .-> tracker
    tracker -- "started, ended, …<br/>via airplay" --> nats
```

- **[shairport-sync](https://github.com/mikebrady/shairport-sync)** receives
  AirPlay and plays it to the sound card. Before it plays, it pauses MPD
  and waits: MPD lets go of the card while paused. While AirPlay plays, MPD
  can't.
- It publishes what the app sends to NATS over MQTT, under the topic
  `airplay` (NATS subjects `airplay.title`, `airplay.artist`, ...). Those
  messages aren't events and aren't kept: only the AirPlay tracker
  listens, and records them as [events](events.md#what-played-through-airplay),
  into the one stream like everything else.
- It is AirPlay 1: lossless, and every Apple device plays to it. The phone
  can't control MPD's music, and the machine can't control the phone's.
- Song information comes from the app playing: an iPhone's music apps send
  title, artist and album. A Mac sending all its sound to the speaker (its
  sound output set to Rotation FM) sends none, so nothing is recorded.
- To play MPD's music again, the phone or Mac stops playing to the speaker
  (or picks another output): until then AirPlay holds the sound card.

## Setting it up

With the [NixOS module](../modules/nixos/README.md):

```nix
services.rotation-fm.airplay = {
  enable = true;
  outputDevice = "hw:CARD=Audio"; # MPD's sound card (ALSA)
};
```

That sets up shairport-sync and runs the AirPlay tracker:

- **shairport-sync** plays to `outputDevice` and pauses MPD first, waiting
  until it let go of the card. It appears as `name` ("Rotation FM").
  That's also its MQTT client ID, which NATS refuses with a space: the
  default has a no-break space, which looks the same.
- **It logs in to NATS** as the user, with the password from
  `nats.passwordFile`. The configuration in the Nix store holds a
  placeholder; when shairport-sync starts, the password is put in, in
  `/run/shairport-sync`, which only `shairport` can read. Changing the
  password and restarting `shairport-sync` is enough.
- **The firewall** opens AirPlay's ports (TCP 5000, UDP 6001-6011) with
  `airplay.openFirewall`, on by default.
- **avahi** runs and publishes: that's how the phone finds the speaker.

Anything else of shairport-sync's goes in `services.shairport-sync.settings`
as usual. Then, on the phone: Control Center → the AirPlay button →
Rotation FM.

## Checking it

```bash
nats sub 'airplay.>'                                  # what shairport-sync hears
nats sub 'rotation-fm.airplay-tracker.>'              # what's recorded
journalctl -u shairport-sync -f
```

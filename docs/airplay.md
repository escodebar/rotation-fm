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

For now shairport-sync is set up by hand, in the NixOS configuration, next to the
[NixOS module](../modules/nixos/README.md). It logs in to NATS like the
other programs. The password goes in with a
[sops-nix template](https://github.com/Mic92/sops-nix#templates): the
configuration in the Nix store holds a placeholder, and the real file, in
`/run/secrets/rendered`, only `shairport` can read.

```nix
{config, pkgs, ...}: {
  services.shairport-sync = {
    enable = true;
    openFirewall = true; # TCP 5000, UDP 6001-6011
    arguments = "-c ${config.sops.templates."shairport-sync.conf".path}";
    settings = {
      general = {
        # In the AirPlay menu. It's also shairport-sync's MQTT client ID, and
        # NATS refuses a space there: a no-break space looks the same.
        name = builtins.fromJSON ''"Rotation\u00a0FM"'';
        output_backend = "alsa";
      };
      alsa.output_device = "hw:CARD=Audio"; # MPD's sound card
      sessioncontrol = {
        run_this_before_play_begins = "${pkgs.mpc}/bin/mpc -q --host=127.0.0.1 pause";
        wait_for_completion = "yes"; # MPD lets go of the card before AirPlay takes it
      };
      metadata.enabled = "yes";
      mqtt = {
        enabled = "yes";
        hostname = "127.0.0.1";
        port = 1883;
        username = config.services.rotation-fm.user;
        password = config.sops.placeholder."rotation-fm/nats-password";
        topic = "airplay";
        publish_parsed = "yes";
      };
    };
  };
  sops.templates."shairport-sync.conf" = {
    file = config.environment.etc."shairport-sync.conf".source;
    owner = "shairport";
    restartUnits = ["shairport-sync.service"];
  };
}
```

And the AirPlay tracker, with the [NixOS module](../modules/nixos/README.md):

```nix
services.rotation-fm.airplay.enable = true;
```

Then, on the phone: Control Center → the AirPlay button → Rotation FM.

The machine needs avahi to be found; shairport-sync's module turns it on.

## Checking it

```bash
nats sub 'airplay.>'                                  # what shairport-sync hears
nats sub 'rotation-fm.airplay-tracker.>'              # what's recorded
journalctl -u shairport-sync -f
```

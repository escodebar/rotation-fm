# Setup

How to get Rotation FM running on a NixOS machine connected to your speakers,
in order. Each step links to where it's explained in full; this page is the
checklist.

What you end up with: MPD playing straight to the sound card, NATS keeping
the events, and Rotation FM running as its own user that nobody logs into,
started at boot. See [architecture](architecture.md) for how the parts fit.

## What you need

- A NixOS machine with a flake-based configuration, with
  [home-manager](https://github.com/nix-community/home-manager)'s and
  [sops-nix](https://github.com/Mic92/sops-nix)'s NixOS modules.
- Your music: one folder per album.
- For the Telegram bot: a bot token from [@BotFather](https://t.me/BotFather),
  and your Telegram user id (the bot tells you yours when you write to it).

## Steps

1. **Add the flake input**, following your nixpkgs:
   [home-manager module: Use it](../modules/home-manager/README.md#use-it).

2. **Make the user that runs it**, with linger, so its services start at
   boot without a login: [Run it on a box nobody logs
   into](../modules/home-manager/README.md#run-it-on-a-box-nobody-logs-into).

3. **Configure MPD** in that user's home-manager configuration: the music
   directory, and an ALSA output naming the sound card (and its mixer, to
   change the volume from Telegram):
   [home-manager module](../modules/home-manager/README.md#use-it),
   [music daemon](mpd.md).

4. **Configure beets** (`programs.beets`): the same music directory as MPD,
   the `musicbrainz` plugin to recognize albums, and MPD's rescan after
   imports: [librarian: Setup](../packages/librarian/README.md#setup).

5. **Set up NATS** in your NixOS configuration: JetStream and MQTT on
   `127.0.0.1`, with a password whose hash goes in the configuration and
   whose value goes in sops: [home-manager module:
   NATS](../modules/home-manager/README.md#nats).

6. **Add the secrets** to your sops file, each readable only by that user:

   | Secret                        | For                                   |
   |-------------------------------|---------------------------------------|
   | `rotation-fm/nats-password`   | publishing and reading the events     |
   | `rotation-fm/telegram-token`  | the bot, from @BotFather              |
   | `rotation-fm/telegram-users`  | the bot's admins: Telegram user ids   |

   They're read from files at run time; none ends up in the Nix store.

7. **Enable Rotation FM** (`services.rotation-fm`): the incoming folders and
   the bot: [home-manager module: Options](../modules/home-manager/README.md#options).

8. **Deploy:** `nixos-rebuild switch`.

## Check it runs

```bash
systemctl status nats
sudo systemctl --user -M rotation-fm@ status mpd 'rotation-fm-*'
```

(`rotation-fm` being the user from step 2.) The event stream service
(`rotation-fm-events`) has run once and exited; the tracker and the bot keep
running. Their logs:

```bash
sudo journalctl _UID=$(id -u rotation-fm) -b
```

Then:

1. Write `/player` to the bot: it shows what's playing.
2. Copy an album into an incoming folder, and tap 📚 Library → 📥 Import.
3. Play it from 💿 Albums. Once it played to the end, it counts.

When something's off, see [operations](operations.md).

## Day to day

To run the commands as that user from your own account, a small helper in
your home-manager configuration:

```nix
home.packages = [
  (pkgs.writeShellScriptBin "rfm" ''
    exec /run/wrappers/bin/sudo -iu rotation-fm "$@"
  '')
];
```

Then `rfm librarian tidy`, `rfm curator stats`, `rfm dj status`.

**Updating:** in your system flake, `nix flake update rotation-fm`, then
`nixos-rebuild switch`. With `systemd.user.startServices = true;` in the
user's home-manager configuration, services whose program changed restart by
themselves. A changed secret alone restarts nothing: restart the bot (or the
tracker) by hand:

```bash
sudo systemctl --user -M rotation-fm@ restart rotation-fm-telegram-bot
```

**Disk space:** a small system disk fills up with old generations. Let NixOS
clean up:

```nix
{config, ...}: {
  nix.gc = { automatic = true; dates = "weekly"; };
  # Before collecting: keep the last 3 generations of the system and of
  # each user's home-manager.
  systemd.services.nix-gc.preStart = ''
    for profile in /nix/var/nix/profiles/system \
                   /nix/var/nix/profiles/per-user/*/home-manager \
                   /home/*/.local/state/nix/profiles/home-manager; do
      if [ -e "$profile" ]; then
        ${config.nix.package}/bin/nix-env --profile "$profile" --delete-generations +3
      fi
    done
  '';
  nix.settings = {
    min-free = 2 * 1024 * 1024 * 1024; # collect when below 2 GB during a build
    max-free = 6 * 1024 * 1024 * 1024; # ... until 6 GB are free
    auto-optimise-store = true;
  };
}
```

Building on another machine (`nixos-rebuild --target-host`, without
`--build-host`) keeps the build's files off the small disk altogether.

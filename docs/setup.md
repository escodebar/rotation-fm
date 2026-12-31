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
  [sops-nix](https://github.com/Mic92/sops-nix)'s NixOS modules (or another
  way to put secrets in files).
- Your music: one folder per album.
- For the Telegram bot: a bot token from [@BotFather](https://t.me/BotFather),
  and your Telegram user id (the bot tells you yours when you write to it).

## Steps

1. **Add the flake input**, following your nixpkgs and home-manager, and its
   NixOS module: [NixOS module: Use it](../modules/nixos/README.md#use-it).

2. **Choose NATS's password** and make its hash, which goes in the
   configuration (the password itself goes in sops, next step):

   ```bash
   nix shell nixpkgs#natscli -c nats server passwd
   ```

3. **Add the secrets** to your sops file, each readable only by the
   `rotation-fm` user:

   | Secret                        | For                                   |
   |-------------------------------|---------------------------------------|
   | `rotation-fm/nats-password`   | publishing and reading the events     |
   | `rotation-fm/telegram-token`  | the bot, from @BotFather              |
   | `rotation-fm/telegram-users`  | the bot's admins: Telegram user ids   |
   | `rotation-fm/share-password`  | the [share](../modules/nixos/README.md#the-share), if you turn it on (read by root) |

   They're read from files at run time; none ends up in the Nix store.

4. **Enable Rotation FM** (`services.rotation-fm`): the sound card (an ALSA
   output in `mpd.extraConfig`, and its mixer, to change the volume from
   Telegram), the incoming folders, NATS's hash and password, and the bot:
   [NixOS module](../modules/nixos/README.md), [music daemon](mpd.md).

5. **Deploy:** `nixos-rebuild switch`.

The module makes the `rotation-fm` user, sets up NATS, and configures that
user's MPD, beets and Rotation FM: see [what it sets
up](../modules/nixos/README.md#what-it-sets-up). To set those up yourself
instead, use the [home-manager module](../modules/home-manager/README.md) on
its own.

## Check it runs

```bash
systemctl status nats
sudo systemctl --user -M rotation-fm@ status mpd 'rotation-fm-*'
```

(`rotation-fm` being the user the module made.) The event stream service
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

# NixOS module

The whole setup in your NixOS configuration: Rotation FM running as its own
user that nobody logs into, started at boot; MPD and beets for that user; and
NATS, which keeps the [events](../../packages/events/README.md). It is a thin
layer over the [home-manager module](../home-manager/README.md), which does
the work for the user; this one makes the user, sets up NATS, and configures
the user's MPD, beets and Rotation FM with sensible defaults.

## Use it

It needs home-manager's NixOS module in your system, and secrets in files
(e.g. from sops-nix's NixOS module). In your system flake:

```nix
inputs.rotation-fm = {
  url = "github:escodebar/rotation-fm";
  inputs.nixpkgs.follows = "nixpkgs";
  inputs.home-manager.follows = "home-manager";
};
```

and in its `modules` list: `home-manager.nixosModules.home-manager`,
`sops-nix.nixosModules.sops` and `rotation-fm.nixosModules.default`. Then:

```nix
{config, ...}: let
  secret = name: config.sops.secrets."rotation-fm/${name}".path;
in {
  services.rotation-fm = {
    enable = true;
    mpd.extraConfig = ''
      audio_output {
        type "alsa"
        name "Speakers"
        device "plughw:CARD=PCH,DEV=0" # CARD: the id in [brackets] in /proc/asound/cards
        mixer_type "software"          # the volume from Telegram
      }
    '';
    incoming = [{path = "/srv/incoming";}];
    nats = {
      passwordHash = "$2a$11$…"; # nix shell nixpkgs#natscli -c nats server passwd
      passwordFile = secret "nats-password";
    };
    telegramBot = {
      enable = true;
      tokenFile = secret "telegram-token";
      allowedUsersFile = secret "telegram-users";
    };
  };

  # Readable only by the user that runs Rotation FM.
  sops.secrets = {
    "rotation-fm/nats-password".owner = "rotation-fm";
    "rotation-fm/telegram-token".owner = "rotation-fm";
    "rotation-fm/telegram-users".owner = "rotation-fm";
  };

  # A folder you copy new albums into from your own account.
  systemd.tmpfiles.rules = ["d /srv/incoming 0755 me users -"];
}
```

The secrets are read from their files at run time; none ends up in the Nix
store. NATS's configuration holds only the password's hash. See the
[home-manager module](../home-manager/README.md) for the sound card (which
device, which mixer), NATS's password, and checking that it runs.

## What it sets up

- **The user** (`rotation-fm`): a home for MPD's database and beets, in the
  `audio` group to use the sound card without a session, with *linger*, so its
  services start at boot without a login. No password and no SSH keys:
  nobody logs in as it.
- **NATS**, as a system service: JetStream (the stream, in `/var/lib/nats`)
  and MQTT, both on `127.0.0.1` only, with one user, `rotation-fm`, and the
  password's hash.
- **The user's home-manager configuration** (`home-manager.users.rotation-fm`):
  - MPD, playing the music directory, with `mpd.extraConfig` (its outputs);
  - beets, with the same music directory, the `musicbrainz` and `fetchart`
    plugins, and MPD's rescan after imports;
  - the home-manager module, with the incoming folders, NATS's user and
    password, the bot, and the AirPlay tracker.
- **`nats`**, NATS's command line, to look at the stream (see
  [events](../../docs/events.md#reading-them)).
- **The share**, if turned on: Samba, offering its incoming folder (see
  [the share](#the-share)).
- **AirPlay**, if turned on: shairport-sync, logging in to NATS with the
  user's password, put in when it starts (see [AirPlay](../../docs/airplay.md#setting-it-up)).

  Anything else goes in `home-manager.users.rotation-fm` as usual. Plugins
  added there join beets' (`lib.mkForce` replaces them); the other settings
  above can be overridden there (`lib.mkForce` for MPD's).

## The share

New albums can also come over the network: turn on the share, and the
machine offers an incoming folder as a Samba (SMB) share, which macOS,
Windows and Linux reach from their file managers.

```nix
services.rotation-fm.share = {
  enable = true;
  passwordFile = config.sops.secrets."rotation-fm/share-password".path;
};
sops.secrets."rotation-fm/share-password" = {}; # read by root, at start
```

On the Mac: Finder → Go → Connect to Server, `smb://<host>/incoming`, log in
as `rotation-fm` with the password (the keychain can keep it). Drag albums in,
one folder per album, then 📥 Import in Telegram (or `librarian import`).

- **The incoming folder**, `share.path`: the first of `incoming`, where you
  already put new albums (on the disk you chose for them). It keeps its own
  `move`: with `move = true`, imported albums move into the library and the
  share empties itself; otherwise they're copied and stay until you clear
  them. Albums waiting for a decision stay either way. Whatever arrives
  through the share belongs to `rotation-fm`, so the folder must be one it
  can write to.
- **Without incoming folders**, the share gets one of its own,
  `/var/lib/rotation-fm/incoming`, made by the module and added to the
  incoming folders with `move = true`. Another `share.path` that isn't an
  incoming folder is added the same way; you make that folder.
- **One login**, `rotation-fm`, with the password from `share.passwordFile`.
  It is Samba's own password, entered into Samba's database when the share
  starts: it doesn't let anyone log in to the machine. Changing the file and
  restarting `samba-smbd` changes it.
- **Only the local network**: addresses in the private ranges (`share.allow`),
  SMB 3 or newer, no guests (they don't even get the list of shares).
  `share.openFirewall` (on by default) opens its port (445) when NixOS's
  firewall is on.
- **Mac-friendly**: Finder's hidden files (`.DS_Store`, `._*`) stay out of
  the folder. With avahi running and publishing (`services.avahi.enable`,
  `services.avahi.settings.publish.disable-publishing = false`), the machine
  announces its share and shows up in Finder's sidebar.
- **Nothing is recorded** about what arrives: the librarian's events say what
  was imported, from which folder.


All under `services.rotation-fm`:

| Option                         | Default                                              |
|--------------------------------|------------------------------------------------------|
| `enable`                       | `false`                                              |
| `user`                         | `"rotation-fm"`: the user it runs as                 |
| `musicDirectory`               | `"/home/rotation-fm/Music"`: MPD's and beets'        |
| `mpd.extraConfig`              | `""`: MPD's outputs (`audio_output { … }`)            |
| `incoming`                     | `[]`: folders `librarian import` looks in, each `{ path; move ? false; }` |
| `nats.passwordHash`            | the bcrypt hash of NATS's password (required)        |
| `nats.passwordFile`            | file with the password itself (required)             |
| `telegramBot.enable`           | `false`                                              |
| `telegramBot.tokenFile`        | file with the token from @BotFather                  |
| `telegramBot.allowedUsers`     | `[]`: the admins' Telegram user ids                  |
| `telegramBot.allowedUsersFile` | `null`: file with more admins                        |
| `telegramBot.volumeRange`      | `null`: see the [home-manager module](../home-manager/README.md#options) |
| `airplay.enable`               | `false`: an [AirPlay](../../docs/airplay.md) speaker (shairport-sync) and the [AirPlay tracker](../../packages/airplay-tracker/README.md) |
| `airplay.name`                 | `"Rotation FM"` (with a no-break space): in the AirPlay menu |
| `airplay.outputDevice`         | `"default"`: the ALSA device it plays to, MPD's sound card (`"hw:CARD=Audio"`) |
| `airplay.version`              | `1`: AirPlay 1, or `2` (with nqptp, see [AirPlay 2](../../docs/airplay.md#airplay-2)) |
| `airplay.openFirewall`         | `true`: open AirPlay's ports in NixOS's firewall      |
| `share.enable`                 | `false`: the [share](#the-share)                     |
| `share.passwordFile`           | file with the share's password (required with it)    |
| `share.path`                   | the first incoming folder, else `"/var/lib/rotation-fm/incoming"`: the folder it offers |
| `share.allow`                  | `["127.0.0.1" "10.0.0.0/8" "172.16.0.0/12" "192.168.0.0/16" "::1" "fe80::/10" "fc00::/7"]`: who may connect |
| `share.openFirewall`           | `true`: open port 445 in NixOS's firewall            |

The `rotation-fm` user's home-manager configuration gets `home.stateVersion`
from the system's `system.stateVersion`, unless you set it there.

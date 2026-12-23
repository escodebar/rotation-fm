# home-manager module

Runs Rotation FM for your user: the listening history, the listening tracker
and (optionally) the Telegram bot as user services, and the `dj` and
`smart-playlists` commands. It reads MPD's and beets' configuration and makes
no decisions about them: you configure `services.mpd` and `programs.beets`
yourself.

## Use it

In your system flake:

```nix
inputs.rotation-fm = {
  url = "github:escodebar/smart-playlists";
  inputs.nixpkgs.follows = "nixpkgs";
};
```

Add `inputs.rotation-fm.homeManagerModules.default` to your home-manager
modules, then:

```nix
{config, ...}: {
  services.mpd = {
    enable = true;
    musicDirectory = "/home/me/Music";
    extraConfig = ''
      audio_output {
        type "alsa"
        name "Speakers"
      }
    '';
  };

  programs.beets = {
    enable = true;
    settings.directory = "/home/me/Music"; # must be MPD's musicDirectory
    mpdIntegration.enableUpdate = true;   # MPD rescans after imports
  };

  sops.secrets."rotation-fm/telegram-token" = {};

  services.rotation-fm = {
    enable = true;
    incoming = [{ path = "/home/me/Incoming"; move = true; }];
    telegramBot = {
      enable = true;
      tokenFile = config.sops.secrets."rotation-fm/telegram-token".path;
      allowedUsers = [ 123456789 ];
    };
  };
}
```

For a box nobody logs into, play straight to the sound card (ALSA, as above):
it doesn't depend on a login session.

## Start at boot

User services normally start when you log in. To start them at boot without a
login, and to let them use the sound card without a session, add this to your
NixOS configuration:

```nix
users.users.me = {
  linger = true;
  extraGroups = [ "audio" ];
};
```

Check on them with `systemctl --user status 'rotation-fm-*'` and
`journalctl --user -u rotation-fm-tracker`.

## Options

| Option                              | Default                                             |
|-------------------------------------|-----------------------------------------------------|
| `enable`                            | `false`                                             |
| `incoming`                          | `[]`: folders `dj import` looks in, each `{ path; move ? false; }` |
| `mpd.host`                          | from `services.mpd.network.listenAddress`           |
| `mpd.passwordFile`                  | `null`: file with MPD's password, if it has one     |
| `listeningHistory.port`             | `8737` (local only)                                 |
| `listeningHistory.database`         | `~/.local/share/rotation-fm/listening-history.db`   |
| `telegramBot.enable`                | `false`                                             |
| `telegramBot.tokenFile`             | file with the token from @BotFather                 |
| `telegramBot.allowedUsers`          | `[]`: Telegram user ids                             |

Services: `rotation-fm-history`, `rotation-fm-tracker`,
`rotation-fm-telegram-bot`. The bot starts after `sops-nix.service`, so the
token file exists when it reads it.

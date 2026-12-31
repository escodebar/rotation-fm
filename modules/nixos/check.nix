# nix flake check: a NixOS system with the module evaluates, and sets up
# what its README says. (No VM: what runs is tested by each package and the
# scenarios.)
{
  lib,
  runCommand,
  nixosSystem,
  modules,
}: let
  system = nixosSystem {
    system = "x86_64-linux";
    modules =
      modules
      ++ [
        {
          # The least a machine needs.
          fileSystems."/" = {
            device = "/dev/disk/by-label/nixos";
            fsType = "ext4";
          };
          boot.loader.grub.device = "nodev";
          system.stateVersion = "26.05";

          services.rotation-fm = {
            enable = true;
            mpd.extraConfig = ''audio_output { type "null" name "silence" }'';
            incoming = [{path = "/srv/incoming";}];
            nats = {
              passwordHash = "$2a$11$hash";
              passwordFile = "/run/secrets/rotation-fm/nats-password";
            };
            airplay.enable = true;
            telegramBot = {
              enable = true;
              tokenFile = "/run/secrets/rotation-fm/telegram-token";
              allowedUsersFile = "/run/secrets/rotation-fm/telegram-users";
            };
          };
        }
      ];
  };
  inherit (system) config;
  home = config.home-manager.users.rotation-fm;
  expect = what: actual: wanted:
    lib.assertMsg (actual == wanted) "${what}: ${builtins.toJSON actual}, not ${builtins.toJSON wanted}";
in
  assert expect "the user lingers" config.users.users.rotation-fm.linger true;
  assert expect "the user's groups" config.users.users.rotation-fm.extraGroups ["audio"];
  assert expect "NATS listens" config.services.nats.settings.host "127.0.0.1";
  assert lib.assertMsg (lib.elem "natscli" (map lib.getName config.environment.systemPackages)) "the nats command is not installed";
  assert expect "NATS's MQTT" config.services.nats.settings.mqtt {
    host = "127.0.0.1";
    port = 1883;
  };
  assert expect "NATS's users" config.services.nats.settings.authorization.users [
    {
      user = "rotation-fm";
      password = "$2a$11$hash";
    }
  ];
  assert expect "MPD's music" home.services.mpd.musicDirectory "/home/rotation-fm/Music";
  assert expect "beets' plugins" (lib.sort lib.lessThan home.programs.beets.settings.plugins) ["fetchart" "mpdupdate" "musicbrainz"];
  assert expect "beets' music" home.programs.beets.settings.directory "/home/rotation-fm/Music";
  assert expect "home-manager's state version" home.home.stateVersion "26.05";
  assert expect "the events' user" home.services.rotation-fm.events.user "rotation-fm";
  assert expect "the events' password" home.services.rotation-fm.events.passwordFile "/run/secrets/rotation-fm/nats-password";
  assert lib.assertMsg (lib.hasInfix "rotation-fm-airplay-tracker" (toString home.systemd.user.services.rotation-fm-airplay-tracker.Service.ExecStart)) "the AirPlay tracker doesn't run";
  assert expect "the bot's token" home.services.rotation-fm.telegramBot.tokenFile "/run/secrets/rotation-fm/telegram-token";
  assert expect "the incoming folders" home.services.rotation-fm.incoming [
    {
      path = "/srv/incoming";
      move = false;
    }
  ];
  # The whole system evaluates, its assertions included, without building it.
    runCommand "rotation-fm-nixos-module" {
      toplevel = builtins.unsafeDiscardStringContext config.system.build.toplevel.drvPath;
    } "touch $out"

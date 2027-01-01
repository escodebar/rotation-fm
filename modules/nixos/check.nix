# nix flake check: a NixOS system with the module evaluates, and sets up
# what its README says. (No VM: what runs is tested by each package and the
# scenarios.)
{
  lib,
  runCommand,
  nixosSystem,
  modules,
  shairport-sync-airplay2,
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
            airplay = {
              enable = true;
              outputDevice = "hw:CARD=Audio";
            };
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
  # The same machine, with AirPlay 2.
  airplay2 = (system.extendModules {modules = [{services.rotation-fm.airplay.version = 2;}];}).config;
  sps = config.services.shairport-sync.settings;
  spsUnit = config.systemd.services.shairport-sync;
  # "+<script> <store conf> <password file> <its copy> shairport": as root, at start.
  spsPassword = lib.splitString " " (lib.removePrefix "+" (lib.head spsUnit.serviceConfig.ExecStartPre));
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
  assert lib.assertMsg (lib.hasInfix "rotation-fm-airplay-tracker --airplay 1" (toString home.systemd.user.services.rotation-fm-airplay-tracker.Service.ExecStart)) "the AirPlay tracker doesn't read AirPlay 1";
  assert lib.assertMsg (lib.hasInfix "rotation-fm-airplay-tracker --airplay 2" (toString airplay2.home-manager.users.rotation-fm.systemd.user.services.rotation-fm-airplay-tracker.Service.ExecStart)) "the AirPlay tracker doesn't read AirPlay 2";
  assert expect "shairport-sync" config.services.shairport-sync.enable true;
  assert expect "the AirPlay name, NATS's client ID: a no-break space" sps.general.name (builtins.fromJSON ''"Rotation\u00a0FM"'');
  assert expect "the sound card" sps.alsa.output_device "hw:CARD=Audio";
  assert expect "MPD paused first, and waited for" sps.sessioncontrol.wait_for_completion "yes";
  assert expect "MQTT to NATS" (removeAttrs sps.mqtt ["password"]) {
    enabled = "yes";
    hostname = "127.0.0.1";
    port = 1883;
    username = "rotation-fm";
    topic = "airplay";
    publish_parsed = "yes";
  };
  assert lib.assertMsg (lib.hasInfix "-c /run/shairport-sync/shairport-sync.conf" spsUnit.serviceConfig.ExecStart) "shairport-sync doesn't read the configuration with the password";
  assert lib.assertMsg (lib.elem "nats.service" spsUnit.after && lib.elem "nats.service" spsUnit.wants) "shairport-sync tries NATS once: it must start after it";
  assert lib.assertMsg (lib.elem 5000 config.networking.firewall.allowedTCPPorts) "AirPlay's port is closed";
  assert lib.assertMsg (!(config.systemd.services ? nqptp) && !(lib.elem 7000 config.networking.firewall.allowedTCPPorts)) "AirPlay 1 needs neither nqptp nor AirPlay 2's ports";
  assert expect "AirPlay 2's shairport-sync" airplay2.services.shairport-sync.package.outPath shairport-sync-airplay2.outPath;
  assert lib.assertMsg (lib.elem "multi-user.target" airplay2.systemd.services.nqptp.wantedBy) "nqptp doesn't start";
  assert lib.assertMsg (lib.elem "nqptp.service" airplay2.systemd.services.shairport-sync.after && lib.elem "nqptp.service" airplay2.systemd.services.shairport-sync.wants) "shairport-sync needs nqptp's clock first";
  assert lib.assertMsg (lib.elem 7000 airplay2.networking.firewall.allowedTCPPorts && lib.elem 5000 airplay2.networking.firewall.allowedTCPPorts) "AirPlay 2's TCP ports are closed";
  assert expect "AirPlay 2's UDP ports" (lib.filter (r: r.from != 6001) airplay2.networking.firewall.allowedUDPPortRanges) [
    {
      from = 319;
      to = 320;
    }
    {
      from = 6000;
      to = 6009;
    }
    {
      from = 32768;
      to = 60999;
    }
  ];
  assert expect "AirPlay 2's TCP range" airplay2.networking.firewall.allowedTCPPortRanges [
    {
      from = 32768;
      to = 60999;
    }
  ];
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
      airplay2 = builtins.unsafeDiscardStringContext airplay2.system.build.toplevel.drvPath;
    } ''
      # shairport-sync's password, put into its configuration for real.
      set -eu
      script=${lib.elemAt spsPassword 0} conf=${lib.elemAt spsPassword 1}
      test "${lib.elemAt spsPassword 2}" = /run/secrets/rotation-fm/nats-password
      test "${lib.elemAt spsPassword 3}" = /run/shairport-sync/shairport-sync.conf
      test "${lib.elemAt spsPassword 4}" = shairport
      if grep -q 'password="[^@]' "$conf"; then echo "a password in the store"; exit 1; fi
      printf '%s\n' 'a"b\c&d$e' > password
      "$script" "$conf" password ./rendered "$(id -un)"
      grep -qF 'password="a\"b\\c&d$e";' rendered || { echo "the password, escaped, isn't in it:"; grep password rendered; exit 1; }
      test "$(stat -c %a rendered)" = 600
      test "$(grep -c password "$conf")" = "$(grep -c password rendered)"
      touch $out
    ''

# NixOS module for Rotation FM: the whole setup. See README.md next to this file.
{homeManagerModule}: {
  config,
  lib,
  options,
  pkgs,
  ...
}: let
  inherit (lib) mkDefault mkEnableOption mkIf mkOption types;
  cfg = config.services.rotation-fm;
  home = config.users.users.${cfg.user}.home;

  # The share offers an incoming folder: the first, else one of its own.
  shareOwnFolder = "/var/lib/rotation-fm/incoming";
  shareIsIncoming = lib.any (folder: toString folder.path == cfg.share.path) cfg.incoming;

  # The share's password, into Samba's own database: rotation-fm-share-password
  # <user> <file> [pdbedit's options]. Not a login password. At every start: the
  # user goes and comes back with the file's password (pdbedit doesn't change one).
  sharePassword = pkgs.writeShellScript "rotation-fm-share-password" ''
    set -eu
    user=$1 file=$2
    shift 2
    password=$(cat "$file")
    pdbedit=${config.services.samba.package}/bin/pdbedit
    "$pdbedit" "$@" -x -u "$user" >/dev/null 2>&1 || true
    printf '%s\n%s\n' "$password" "$password" | "$pdbedit" "$@" -a -t -u "$user" >/dev/null
  '';
  # shairport-sync's configuration in the store holds this; when it starts,
  # root puts NATS's password in, in a copy only shairport can read.
  passwordPlaceholder = "@ROTATION_FM_NATS_PASSWORD@";
  airplayPassword = pkgs.writeShellScript "rotation-fm-airplay-password" ''
    set -eu
    conf=$1 file=$2 out=$3 owner=$4
    password=$(cat "$file")
    password=''${password//\\/\\\\} # libconfig's string escapes: \ and \"
    password=''${password//\"/\\\"}
    text=$(cat "$conf")
    umask 077
    printf '%s\n' "''${text//${passwordPlaceholder}/"$password"}" > "$out.new"
    chown "$owner" "$out.new"
    mv "$out.new" "$out"
  '';
  airplayConf = "/run/shairport-sync/shairport-sync.conf";
in {
  options.services.rotation-fm = {
    enable = mkEnableOption "Rotation FM: the user that runs it, NATS, and that user's MPD and beets";
    user = mkOption {
      type = types.str;
      default = "rotation-fm";
      description = "The user Rotation FM runs as; nobody logs in as it.";
    };
    musicDirectory = mkOption {
      type = types.str;
      default = "${home}/Music";
      defaultText = lib.literalExpression ''"/home/rotation-fm/Music"'';
      description = "The library: MPD's music directory, and beets'.";
    };
    mpd.extraConfig = mkOption {
      type = types.lines;
      default = "";
      description = "MPD's outputs (`audio_output { … }`), and anything else for its configuration.";
    };
    incoming = mkOption {
      type = types.listOf (types.attrsOf types.anything);
      default = [];
      example = lib.literalExpression ''[ { path = "/srv/incoming"; } ]'';
      description = "Folders `librarian import` looks in: the home-manager module's `incoming`.";
    };
    nats = {
      passwordHash = mkOption {
        type = types.str;
        description = "The bcrypt hash of NATS's password (`nats server passwd`); it can sit in the Nix store.";
      };
      passwordFile = mkOption {
        type = types.str;
        example = lib.literalExpression ''config.sops.secrets."rotation-fm/nats-password".path'';
        description = "File with NATS's password itself, readable by the user. Read at run time.";
      };
    };
    share = {
      enable = mkEnableOption "the share: an incoming folder offered over the network (Samba)";
      passwordFile = mkOption {
        type = types.str;
        example = lib.literalExpression ''config.sops.secrets."rotation-fm/share-password".path'';
        description = "File with the share's password, for its one login (the user). Read by root when the share starts.";
      };
      path = mkOption {
        type = types.str;
        default =
          if cfg.incoming != []
          then toString (lib.head cfg.incoming).path
          else shareOwnFolder;
        defaultText = lib.literalExpression ''the first incoming folder's path, else "/var/lib/rotation-fm/incoming"'';
        description = "The folder the share offers. An incoming folder keeps its own `move`; any other is added to the incoming folders with `move = true`. The user must be able to write to it.";
      };
      allow = mkOption {
        type = types.listOf types.str;
        default = ["127.0.0.1" "10.0.0.0/8" "172.16.0.0/12" "192.168.0.0/16" "::1" "fe80::/10" "fc00::/7"];
        description = "Who may connect: addresses and networks (Samba's `hosts allow`). By default the local network.";
      };
      openFirewall = mkOption {
        type = types.bool;
        default = true;
        description = "Open the share's port (445) in NixOS's firewall.";
      };
    };
    airplay = {
      enable = mkEnableOption "an AirPlay speaker (shairport-sync) and the AirPlay tracker";
      name = mkOption {
        type = types.str;
        default = builtins.fromJSON ''"Rotation\u00a0FM"'';
        defaultText = lib.literalExpression ''"Rotation FM", with a no-break space'';
        description = "The name in the AirPlay menu. It's also shairport-sync's MQTT client ID: NATS refuses spaces there, a no-break space looks the same.";
      };
      outputDevice = mkOption {
        type = types.str;
        default = "default";
        example = "hw:CARD=Audio";
        description = "The ALSA device AirPlay plays to: MPD's sound card.";
      };
      version = mkOption {
        type = types.enum [1 2];
        default = 1;
        description = "AirPlay 1, or AirPlay 2 (several speakers in sync, the Home app; needs nqptp on UDP 319-320 and more open ports).";
      };
      openFirewall = mkOption {
        type = types.bool;
        default = true;
        description = "Open AirPlay's ports in NixOS's firewall (AirPlay 1: TCP 5000, UDP 6001-6011; AirPlay 2 adds TCP 7000, UDP 319-320 and 6000-6009, and TCP and UDP 32768-60999).";
      };
    };
    telegramBot = mkOption {
      type = types.attrsOf types.anything;
      default = {};
      example = lib.literalExpression ''{ enable = true; tokenFile = config.sops.secrets."rotation-fm/telegram-token".path; }'';
      description = "The bot: the home-manager module's `telegramBot` (enable, tokenFile, allowedUsers, allowedUsersFile, volumeRange).";
    };
  };

  config = lib.mkMerge [
    (mkIf cfg.enable {
      assertions = [
        {
          assertion = options ? home-manager;
          message = "services.rotation-fm needs home-manager's NixOS module (home-manager.nixosModules.home-manager) in your system.";
        }
      ];

      users.users.${cfg.user} = {
        isNormalUser = true; # a home for MPD's database and beets
        linger = true; # its services start at boot, without a login
        extraGroups = ["audio"]; # the sound card, without a session
      };

      environment.systemPackages = [pkgs.natscli]; # nats: to look at the stream

      services.nats = {
        enable = true;
        jetstream = true; # the stream, in /var/lib/nats
        serverName = mkDefault "rotation-fm";
        settings = {
          host = "127.0.0.1"; # only from this machine
          mqtt = {
            host = "127.0.0.1";
            port = 1883;
          };
          authorization.users = [
            {
              user = cfg.user;
              password = cfg.nats.passwordHash;
            }
          ];
        };
      };
    })
    (mkIf (cfg.enable && cfg.share.enable) {
      # Its own folder, if it has one: whatever arrives belongs to the user, so it moves.
      # A folder of yours stays as you made it.
      systemd.tmpfiles.rules = lib.optional (cfg.share.path == shareOwnFolder && !shareIsIncoming) "d ${shareOwnFolder} 0750 ${cfg.user} users -";

      services.samba = {
        enable = true;
        nmbd.enable = false; # NetBIOS names: mDNS (avahi) finds it instead
        winbindd.enable = false; # no domain
        settings = {
          global = {
            "server min protocol" = "SMB3";
            "hosts allow" = lib.concatStringsSep " " cfg.share.allow;
            "hosts deny" = "ALL";
            "map to guest" = "Never";
            "restrict anonymous" = 2; # no anonymous sessions: not even the list of shares
            "load printers" = "no";
            "disable spoolss" = "yes";
          };
          incoming = {
            path = cfg.share.path;
            "valid users" = cfg.user;
            "force user" = cfg.user;
            "read only" = "no";
            "create mask" = "0640";
            "directory mask" = "0750";
            # Finder's metadata in extended attributes, its hidden files kept out.
            "vfs objects" = "fruit streams_xattr";
            "veto files" = "/.DS_Store/._*/";
            "delete veto files" = "yes";
          };
        };
      };
      systemd.services.samba-smbd.serviceConfig.ExecStartPre = ["${sharePassword} ${cfg.user} ${cfg.share.passwordFile}"];
      networking.firewall.allowedTCPPorts = mkIf cfg.share.openFirewall [445];
      # Finder's sidebar: the machine announces its share over mDNS, when avahi
      # runs (this Samba doesn't announce itself).
      services.avahi.extraServiceFiles.rotation-fm-share = ''
        <?xml version="1.0" standalone='no'?>
        <!DOCTYPE service-group SYSTEM "avahi-service.dtd">
        <service-group>
          <name replace-wildcards="yes">%h</name>
          <service>
            <type>_smb._tcp</type>
            <port>445</port>
          </service>
        </service-group>
      '';
    })
    (mkIf (cfg.enable && cfg.airplay.enable) {
      services.shairport-sync = {
        enable = true;
        inherit (cfg.airplay) openFirewall;
        package = mkIf (cfg.airplay.version == 2) pkgs.shairport-sync-airplay2;
        arguments = "-c ${airplayConf}";
        settings = {
          general = {
            inherit (cfg.airplay) name;
            output_backend = "alsa";
          };
          alsa.output_device = cfg.airplay.outputDevice;
          sessioncontrol = {
            run_this_before_play_begins = "${pkgs.mpc}/bin/mpc -q --host=127.0.0.1 pause";
            wait_for_completion = "yes"; # MPD lets go of the card before AirPlay takes it
          };
          metadata.enabled = "yes";
          mqtt = {
            enabled = "yes";
            hostname = "127.0.0.1";
            port = config.services.nats.settings.mqtt.port;
            username = cfg.user;
            password = passwordPlaceholder;
            topic = "airplay";
            publish_parsed = "yes";
          };
        };
      };
      systemd.services.shairport-sync = {
        # It tries NATS once, at start.
        after = ["nats.service"];
        wants = ["nats.service"];
        serviceConfig.ExecStartPre = ["+${airplayPassword} ${config.environment.etc."shairport-sync.conf".source} ${cfg.nats.passwordFile} ${airplayConf} ${config.services.shairport-sync.user}"];
      };
    })
    (mkIf (cfg.enable && cfg.airplay.enable && cfg.airplay.version == 2) {
      # AirPlay 2's clock: its own unit, from the package.
      systemd.packages = [pkgs.nqptp];
      systemd.services.nqptp.wantedBy = ["multi-user.target"];
      systemd.services.shairport-sync = {
        after = ["nqptp.service"];
        wants = ["nqptp.service"];
      };
      networking.firewall = mkIf cfg.airplay.openFirewall {
        allowedTCPPorts = [7000];
        allowedTCPPortRanges = [
          {
            from = 32768;
            to = 60999;
          }
        ];
        allowedUDPPortRanges = [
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
      };
    })
    # Only with home-manager's NixOS module: without it, the assertion above says so.
    (lib.optionalAttrs (options ? home-manager) {
      home-manager.users.${cfg.user} = mkIf cfg.enable {
        imports = [homeManagerModule];
        home.stateVersion = mkDefault config.system.stateVersion;

        services.mpd = {
          enable = true;
          musicDirectory = cfg.musicDirectory;
          extraConfig = cfg.mpd.extraConfig;
        };

        programs.beets = {
          enable = true;
          settings.directory = mkDefault cfg.musicDirectory; # must be MPD's
          settings.plugins = ["musicbrainz" "fetchart"]; # releases, and their covers; more merge in
          mpdIntegration.enableUpdate = mkDefault true; # MPD rescans after imports
        };

        services.rotation-fm = {
          enable = true;
          incoming =
            cfg.incoming
            ++ lib.optional (cfg.share.enable && !shareIsIncoming) {
              path = cfg.share.path;
              move = true;
            };
          inherit (cfg) telegramBot;
          airplay = {inherit (cfg.airplay) enable version;};
          events = {
            inherit (cfg) user;
            passwordFile = cfg.nats.passwordFile;
          };
        };
      };
    })
  ];
}

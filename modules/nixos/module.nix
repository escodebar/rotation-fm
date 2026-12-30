# NixOS module for Rotation FM: the whole setup. See README.md next to this file.
{homeManagerModule}: {
  config,
  lib,
  options,
  ...
}: let
  inherit (lib) mkDefault mkEnableOption mkIf mkOption types;
  cfg = config.services.rotation-fm;
  home = config.users.users.${cfg.user}.home;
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
          inherit (cfg) incoming telegramBot;
          events = {
            inherit (cfg) user;
            passwordFile = cfg.nats.passwordFile;
          };
        };
      };
    })
  ];
}

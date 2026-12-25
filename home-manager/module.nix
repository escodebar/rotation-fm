# home-manager module for Rotation FM. See README.md next to this file.
{packages}: {
  config,
  lib,
  pkgs,
  ...
}: let
  inherit (lib) mkEnableOption mkIf mkOption types;
  cfg = config.services.rotation-fm;
  mpd = config.services.mpd;
  pkgSet = packages.${pkgs.stdenv.hostPlatform.system};

  # Setting beets' plugins replaces its default list, which holds musicbrainz.
  beets = config.programs.beets.settings;
  beetsPlugins = lib.concatMap (p: lib.splitString " " p) (lib.toList (beets.plugins or ["musicbrainz"]));
  beetsHasMusicBrainz = lib.elem "musicbrainz" beetsPlugins || (beets.musicbrainz.enabled or false) == true;

  mpdHost =
    if cfg.mpd.host != null
    then cfg.mpd.host
    else if mpd.network.listenAddress == "any"
    then "localhost"
    else mpd.network.listenAddress;

  incoming = lib.concatMapStringsSep ":" (f: f.path + lib.optionalString f.move "=move") cfg.incoming;

  environment =
    {
      MPD_PORT = toString mpd.network.port;
      LISTENING_HISTORY_URL = "http://127.0.0.1:${toString cfg.listeningHistory.port}";
      LISTENING_HISTORY_DB = cfg.listeningHistory.database;
      PLAYLISTS_DIR = mpd.playlistDirectory;
      LIBRARIAN_STATE = "${config.xdg.dataHome}/rotation-fm/librarian";
      BEETSDIR = "${config.xdg.configHome}/beets";
    }
    // lib.optionalAttrs (cfg.incoming != []) {LIBRARIAN_INCOMING = incoming;};

  # Runs a command with Rotation FM's configuration, including the MPD
  # password, which is read from its file at run time (never in the store).
  withConfig = name: program:
    pkgs.writeShellScriptBin name ''
      ${lib.concatStrings (lib.mapAttrsToList (k: v: "export ${k}=${lib.escapeShellArg v}\n") environment)}
      ${
        if cfg.mpd.passwordFile != null
        then ''export MPD_HOST="$(< ${lib.escapeShellArg cfg.mpd.passwordFile})@${mpdHost}"''
        else "export MPD_HOST=${lib.escapeShellArg mpdHost}"
      }
      exec ${program} "$@"
    '';

  commands = {
    dj = withConfig "dj" (lib.getExe pkgSet.dj);
    librarian = withConfig "librarian" (lib.getExe pkgSet.librarian);
    smart-playlists = withConfig "smart-playlists" (lib.getExe pkgSet.playlist-generator);
    listening-history = withConfig "rotation-fm-listening-history" (lib.getExe pkgSet.listening-history);
    listening-tracker = withConfig "rotation-fm-listening-tracker" (lib.getExe pkgSet.listening-tracker);
    telegram-bot = withConfig "rotation-fm-telegram-bot" (lib.getExe pkgSet.telegram-bot);
  };

  service = description: command: extra:
    lib.recursiveUpdate {
      Unit.Description = description;
      Service = {
        ExecStart = lib.getExe command;
        Restart = "on-failure";
        RestartSec = 10;
      };
      Install.WantedBy = ["default.target"];
    }
    extra;
in {
  options.services.rotation-fm = {
    enable = mkEnableOption "Rotation FM, album playlists from your listening history";

    mpd = {
      host = mkOption {
        type = types.nullOr types.str;
        default = null;
        description = "Where to reach MPD. Default: from `services.mpd.network.listenAddress` (`localhost` when it listens on `any`).";
      };
      passwordFile = mkOption {
        type = types.nullOr types.str;
        default = null;
        example = lib.literalExpression ''config.sops.secrets."mpd-password".path'';
        description = "File holding MPD's password, if MPD has one. Read at run time.";
      };
    };

    listeningHistory = {
      port = mkOption {
        type = types.port;
        default = 8737;
        description = "Port of the listening history service (local only).";
      };
      database = mkOption {
        type = types.str;
        default = "${config.xdg.dataHome}/rotation-fm/listening-history.db";
        defaultText = lib.literalExpression ''"''${config.xdg.dataHome}/rotation-fm/listening-history.db"'';
        description = "Where the listening history is stored.";
      };
    };

    incoming = mkOption {
      type = types.listOf (types.submodule {
        options = {
          path = mkOption {
            type = types.str;
            description = "Folder new albums are copied into.";
          };
          move = mkOption {
            type = types.bool;
            default = false;
            description = "Move the files into the library instead of copying them.";
          };
        };
      });
      default = [];
      example = lib.literalExpression ''[ { path = "/home/me/Incoming"; move = true; } ]'';
      description = "Folders `librarian import` looks for new music in.";
    };

    telegramBot = {
      enable = mkEnableOption "the Telegram bot";
      tokenFile = mkOption {
        type = types.str;
        example = lib.literalExpression ''config.sops.secrets."rotation-fm/telegram-token".path'';
        description = "File holding the bot token from @BotFather. Read at run time.";
      };
      allowedUsers = mkOption {
        type = types.listOf types.int;
        default = [];
        description = "Telegram user ids of the bot's admins. Others can ask to be let in as guests.";
      };
      allowedUsersFile = mkOption {
        type = types.nullOr types.str;
        default = null;
        example = lib.literalExpression ''config.sops.secrets."rotation-fm/telegram-users".path'';
        description = "File with more admins' user ids (separated by commas, spaces or lines), to keep them out of the configuration and the Nix store. Read at run time.";
      };
      volumeRange = mkOption {
        type = types.nullOr types.ints.positive;
        default = null;
        example = 42;
        description = "Range in dB of the sound card's volume control that MPD turns (its ALSA mixer): the player's volume levels are then spaced evenly in dB. `amixer -c <card> sget <control>` at 0% shows it.";
      };
    };
  };

  config = mkIf cfg.enable {
    assertions = [
      {
        assertion = mpd.enable;
        message = "services.rotation-fm needs services.mpd: Rotation FM reads MPD's configuration.";
      }
    ];
    warnings =
      lib.optional (!config.programs.beets.enable)
      "services.rotation-fm: programs.beets is not enabled; albums are read from and imported into beets."
      ++ lib.optional (
        config.programs.beets.enable
        && (config.programs.beets.settings.directory or null) != mpd.musicDirectory
      )
      "services.rotation-fm: programs.beets.settings.directory should be services.mpd.musicDirectory (${mpd.musicDirectory}), or tracks can't be matched."
      ++ lib.optional (config.programs.beets.enable && !beetsHasMusicBrainz)
      "services.rotation-fm: programs.beets.settings.plugins replaces beets' default plugins and lacks \"musicbrainz\": imports will find no matching releases. Add it: programs.beets.settings.plugins = [\"musicbrainz\"];";

    home.packages = [commands.dj commands.librarian commands.smart-playlists];

    # The librarian was called music-library: keep the albums waiting for a decision.
    home.activation.rotationFmLibrarianState = lib.hm.dag.entryAfter ["writeBoundary"] ''
      old="${config.xdg.dataHome}/rotation-fm/music-library"
      new="${config.xdg.dataHome}/rotation-fm/librarian"
      if [ -d "$old" ] && [ ! -e "$new" ]; then
        run mv "$old" "$new"
      fi
    '';

    systemd.user.services = {
      rotation-fm-history = service "Rotation FM listening history" commands.listening-history {};
      rotation-fm-tracker = service "Rotation FM listening tracker" commands.listening-tracker {
        Unit = {
          After = ["mpd.service" "rotation-fm-history.service"];
          Wants = ["rotation-fm-history.service"];
        };
      };
      rotation-fm-telegram-bot = mkIf cfg.telegramBot.enable (
        service "Rotation FM Telegram bot" commands.telegram-bot {
          Unit.After = ["sops-nix.service" "rotation-fm-history.service"];
          Service.Environment =
            [
              "TELEGRAM_BOT_TOKEN_FILE=${cfg.telegramBot.tokenFile}"
              "TELEGRAM_ALLOWED_USERS=${lib.concatMapStringsSep "," toString cfg.telegramBot.allowedUsers}"
            ]
            ++ lib.optional (cfg.telegramBot.allowedUsersFile != null)
            "TELEGRAM_ALLOWED_USERS_FILE=${cfg.telegramBot.allowedUsersFile}"
            ++ lib.optional (cfg.telegramBot.volumeRange != null)
            "TELEGRAM_VOLUME_RANGE=${toString cfg.telegramBot.volumeRange}";
        }
      );
    };
  };
}

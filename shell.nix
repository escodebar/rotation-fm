{pkgs, ...}: let
  python = pkgs.python3.withPackages (ps: [
    ps.beets-minimal # librarian; the curator reads its database
    ps.python-mpd2 # mpd-tracker, dj
    ps.paho-mqtt # events: publishing
    ps.nats-py # events: reading the stream
    ps.bcrypt # events' tests: a NATS with a password
    ps.python-telegram-bot # telegram-bot
    ps.cairosvg # telegram-bot: the records
    ps.pillow # telegram-bot: the profile picture, a JPG
    ps.pytest
    ps.pytest-bdd # features/: the whole system, in Gherkin
  ]);
  # Run the components from this checkout (PYTHONPATH is set in shellHook).
  command = name: module:
    pkgs.writeShellScriptBin name ''exec ${python}/bin/python -m ${module} "$@"'';
in
  pkgs.mkShell {
    packages = [
      python
      (command "rotation-fm-events" "rotation_fm.events")
      (command "mpd-tracker" "rotation_fm.mpd_tracker")
      (command "airplay-tracker" "rotation_fm.airplay_tracker")
      (command "curator" "rotation_fm.curator")
      (command "librarian" "rotation_fm.librarian")
      (command "dj" "rotation_fm.dj")
      (command "telegram-bot" "rotation_fm.telegram_bot")
      pkgs.mpc
      pkgs.nats-server # the event stream
      pkgs.natscli # nats sub 'rotation-fm.>'
      pkgs.mpd
      pkgs.flac # the tests make tiny albums with it; the librarian checks FLAC files
      pkgs.ffmpeg-headless # the librarian checks other formats
    ];
    FONTCONFIG_FILE = pkgs.makeFontsConf {fontDirectories = [pkgs.inter];}; # the record's lettering
    shellHook = ''
      root=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
      export PYTHONPATH="$(printf "%s:" "$root"/packages/*)${PYTHONPATH:-}"
    '';
  }

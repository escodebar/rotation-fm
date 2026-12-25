{pkgs, ...}: let
  python = pkgs.python3.withPackages (ps: [
    ps.beets-minimal # librarian; the playlist-generator reads its database
    ps.python-mpd2 # listening-tracker, dj
    ps.python-telegram-bot # telegram-bot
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
      (command "listening-history" "oldaq.music.listening_history")
      (command "listening-tracker" "oldaq.music.listening_tracker")
      (command "smart-playlists" "oldaq.music.playlist_generator")
      (command "librarian" "oldaq.music.librarian")
      (command "dj" "oldaq.music.dj")
      (command "telegram-bot" "oldaq.music.telegram_bot")
      pkgs.mpc
      pkgs.mpd
      pkgs.flac # the tests make tiny albums with it; the librarian checks FLAC files
      pkgs.ffmpeg-headless # the librarian checks other formats
    ];
    shellHook = ''
      root=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
      export PYTHONPATH="$root/listening-history:$root/listening-tracker:$root/playlist-generator:$root/librarian:$root/clients/dj:$root/clients/telegram-bot''${PYTHONPATH:+:$PYTHONPATH}"
    '';
  }

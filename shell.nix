{pkgs, ...}: let
  python = pkgs.python3.withPackages (ps: [
    ps.beets-minimal # music-library; the playlist-generator reads its database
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
      (command "music-library" "oldaq.music.music_library")
      (command "dj" "oldaq.music.dj")
      (command "telegram-bot" "oldaq.music.telegram_bot")
      pkgs.mpc
      pkgs.mpd
      pkgs.flac # the tests make tiny albums with it
    ];
    shellHook = ''
      root=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
      export PYTHONPATH="$root/listening-history:$root/listening-tracker:$root/playlist-generator:$root/music-library:$root/clients/dj:$root/clients/telegram-bot''${PYTHONPATH:+:$PYTHONPATH}"
    '';
  }

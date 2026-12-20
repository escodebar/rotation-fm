{pkgs, ...}: let
  smart-playlists = pkgs.callPackage ./package.nix {};
  python = pkgs.python3.withPackages (ps: [
    ps.docopt-ng
    ps.pytest
    ps.python-mpd2
  ]);
in
  pkgs.mkShell {
    packages = [
      smart-playlists
      python
      # For the end-to-end tests and for trying things out locally.
      pkgs.ffmpeg
      pkgs.mpc
      pkgs.mpd
    ];
    shellHook = ''
      PROJECT_ROOT=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
      export PYTHONPATH="$PROJECT_ROOT/src:$PYTHONPATH"
    '';
  }

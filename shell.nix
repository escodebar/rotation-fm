{pkgs, ...}: let
  python = pkgs.python3.withPackages (ps: [
    ps.docopt-ng
    ps.pytest
    ps.python-mpd2
  ]);
in
  pkgs.mkShell {
    packages = [
      python
      # For the end-to-end tests and for trying things out locally.
      pkgs.ffmpeg
      pkgs.mpc
      pkgs.mpd
    ];
    shellHook = ''
    '';
  }

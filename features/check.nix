# Runs the scenarios against the packaged system: nix flake check.
{
  runCommand,
  python3,
  mpd,
  flac,
  lib,
  listening-history,
  listening-tracker,
  playlist-generator,
  music-library,
  dj,
  telegram-bot,
}: let
  python = python3.withPackages (ps: [ps.pytest ps.pytest-bdd ps.python-mpd2]);
  path = lib.makeBinPath [
    listening-history
    listening-tracker
    playlist-generator
    music-library
    dj
    telegram-bot
    python3.pkgs.beets
    mpd
    flac
  ];
in
  runCommand "rotation-fm-features" {} ''
    cp -r ${./.} features
    chmod -R u+w features
    export PATH=${path}:$PATH HOME=$TMPDIR
    unset SSL_CERT_FILE NIX_SSL_CERT_FILE # Nix points them at a missing file; the bot loads them at startup
    ${python}/bin/pytest features -p no:cacheprovider
    touch $out
  ''

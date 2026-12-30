# Runs the scenarios against the packaged system: nix flake check.
{
  runCommand,
  python3,
  mpd,
  flac,
  lib,
  makeFontsConf,
  inter,
  nats-server,
  events,
  listening-tracker,
  curator,
  librarian,
  dj,
  telegram-bot,
}: let
  # The bot's modules too: a record the player shows is compared with what its vinyl draws.
  python = python3.withPackages (ps: [ps.pytest ps.pytest-bdd ps.python-mpd2 events (ps.toPythonModule telegram-bot)]);
  path = lib.makeBinPath [
    nats-server
    events
    listening-tracker
    curator
    librarian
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
    export PATH=${path}:$PATH HOME=$TMPDIR FONTCONFIG_FILE=${makeFontsConf {fontDirectories = [inter];}}
    unset SSL_CERT_FILE NIX_SSL_CERT_FILE # Nix points them at a missing file; the bot loads them at startup
    ${python}/bin/pytest features -p no:cacheprovider
    touch $out
  ''

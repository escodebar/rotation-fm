{
  lib,
  python3Packages,
  mpd,
  flac,
  curator,
  events,
  nats-server,
}:
python3Packages.buildPythonApplication {
  pname = "rotation-fm-dj";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./rotation_fm ./tests];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [python3Packages.python-mpd2 events];

  # dj runs curator.
  makeWrapperArgs = ["--prefix" "PATH" ":" (lib.makeBinPath [curator])];

  pythonImportsCheck = ["rotation_fm.dj"];
  # The tests run dj against a real MPD with tiny albums made with flac.
  nativeCheckInputs = [python3Packages.pytestCheckHook mpd flac nats-server];

  meta = {
    description = "Plays the playlists album by album through MPD";
    license = lib.licenses.gpl3Plus;
    mainProgram = "dj";
  };
}

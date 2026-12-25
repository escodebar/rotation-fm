{
  lib,
  python3Packages,
  mpd,
  flac,
  playlist-generator,
}:
python3Packages.buildPythonApplication {
  pname = "rotation-fm-dj";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./oldaq ./tests];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [python3Packages.python-mpd2];

  # dj runs smart-playlists.
  makeWrapperArgs = ["--prefix" "PATH" ":" (lib.makeBinPath [playlist-generator])];

  pythonImportsCheck = ["oldaq.music.dj"];
  # The tests run dj against a real MPD with tiny albums made with flac.
  nativeCheckInputs = [python3Packages.pytestCheckHook mpd flac];

  meta = {
    description = "Plays the smart playlists album by album through MPD";
    license = lib.licenses.gpl3Plus;
    mainProgram = "dj";
  };
}

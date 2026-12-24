{
  lib,
  python3Packages,
  playlist-generator,
  music-library,
}:
python3Packages.buildPythonApplication {
  pname = "rotation-fm-dj";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./oldaq];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [python3Packages.python-mpd2];

  # dj runs smart-playlists and music-library.
  makeWrapperArgs = ["--prefix" "PATH" ":" (lib.makeBinPath [playlist-generator music-library])];

  pythonImportsCheck = ["oldaq.music.dj"];

  meta = {
    description = "Plays the smart playlists album by album through MPD";
    license = lib.licenses.gpl3Plus;
    mainProgram = "dj";
  };
}

{
  lib,
  python3Packages,
}:
python3Packages.buildPythonApplication {
  pname = "rotation-fm-playlist-generator";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./oldaq ./tests];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [python3Packages.beets];

  pythonImportsCheck = ["oldaq.music.playlist_generator"];
  nativeCheckInputs = [python3Packages.pytestCheckHook];

  meta = {
    description = "Writes the smart playlists as m3u files";
    license = lib.licenses.gpl3Plus;
    mainProgram = "smart-playlists";
  };
}

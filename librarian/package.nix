{
  lib,
  python3Packages,
}:
python3Packages.buildPythonApplication {
  pname = "rotation-fm-librarian";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./oldaq];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [python3Packages.beets];

  # Changes to the library go through the beets command line, of the same beets.
  makeWrapperArgs = ["--prefix" "PATH" ":" (lib.makeBinPath [python3Packages.beets])];

  pythonImportsCheck = ["oldaq.music.librarian"];

  meta = {
    description = "Keeps the music library: imports new music";
    license = lib.licenses.gpl3Plus;
    mainProgram = "librarian";
  };
}

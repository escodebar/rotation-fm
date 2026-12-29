{
  lib,
  python3Packages,
  flac,
  ffmpeg-headless,
  events,
  nats-server,
}:
python3Packages.buildPythonApplication {
  pname = "rotation-fm-librarian";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./rotation_fm ./tests];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [python3Packages.beets events];

  # Changes to the library go through the beets command line, of the same
  # beets; flac and ffmpeg check that tracks play to the end.
  makeWrapperArgs = ["--prefix" "PATH" ":" (lib.makeBinPath [python3Packages.beets flac ffmpeg-headless])];
  # The tests run against the real thing (NATS, MPD), not the fakes: see docs/development.md.
  preCheck = "export ROTATION_FM_TESTS=real";
  nativeCheckInputs = [python3Packages.pytestCheckHook python3Packages.beets flac ffmpeg-headless nats-server];

  pythonImportsCheck = ["rotation_fm.librarian"];

  meta = {
    description = "Keeps the music library: imports new music";
    license = lib.licenses.gpl3Plus;
    mainProgram = "librarian";
  };
}

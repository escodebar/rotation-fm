{
  lib,
  python3Packages,
  events,
  nats-server,
}:
python3Packages.buildPythonApplication {
  pname = "rotation-fm-curator";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./README.md ./rotation_fm ./tests];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [python3Packages.beets events];

  pythonImportsCheck = ["rotation_fm.curator"];
  # The tests run against the real thing (NATS, MPD), not the fakes: see docs/development.md.
  preCheck = "export ROTATION_FM_TESTS=real";
  nativeCheckInputs = [python3Packages.pytestCheckHook nats-server];

  meta = {
    description = "Writes the playlists as m3u files";
    license = lib.licenses.gpl3Plus;
    mainProgram = "curator";
  };
}

{
  lib,
  python3Packages,
  events,
  nats-server,
}:
python3Packages.buildPythonApplication {
  pname = "rotation-fm-listening-tracker";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./rotation_fm ./tests];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [python3Packages.python-mpd2 events];

  pythonImportsCheck = ["rotation_fm.listening_tracker"];
  # The tests run against the real thing (NATS, MPD), not the fakes: see docs/development.md.
  preCheck = "export ROTATION_FM_TESTS=real";
  nativeCheckInputs = [python3Packages.pytestCheckHook nats-server];

  meta = {
    description = "Follows MPD and records what is listened to";
    license = lib.licenses.gpl3Plus;
    mainProgram = "listening-tracker";
  };
}

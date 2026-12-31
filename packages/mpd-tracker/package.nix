{
  lib,
  python3Packages,
  events,
  nats-server,
}:
python3Packages.buildPythonApplication {
  pname = "rotation-fm-mpd-tracker";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./rotation_fm ./tests];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [python3Packages.python-mpd2 events];

  pythonImportsCheck = ["rotation_fm.mpd_tracker"];
  nativeCheckInputs = [python3Packages.pytestCheckHook nats-server];

  meta = {
    description = "Follows MPD and records what is listened to";
    license = lib.licenses.gpl3Plus;
    mainProgram = "mpd-tracker";
  };
}

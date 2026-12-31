{
  lib,
  python3Packages,
  events,
  nats-server,
}:
python3Packages.buildPythonApplication {
  pname = "rotation-fm-airplay-tracker";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./rotation_fm ./tests];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [python3Packages.nats-py events];

  pythonImportsCheck = ["rotation_fm.airplay_tracker"];
  nativeCheckInputs = [python3Packages.pytestCheckHook nats-server];

  meta = {
    description = "Follows what shairport-sync hears and records what played through AirPlay";
    license = lib.licenses.gpl3Plus;
    mainProgram = "airplay-tracker";
  };
}

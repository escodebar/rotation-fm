{
  lib,
  python3Packages,
  nats-server,
  flac,
}:
python3Packages.buildPythonPackage {
  pname = "rotation-fm-events"; # a library: named as its Python project
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./rotation_fm ./tests];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [python3Packages.paho-mqtt python3Packages.nats-py];

  pythonImportsCheck = ["rotation_fm.events"];
  nativeCheckInputs = [python3Packages.pytestCheckHook python3Packages.bcrypt nats-server flac]; # flac: the tiny albums

  meta = {
    description = "What happened in Rotation FM: published to NATS, kept in one stream";
    mainProgram = "rotation-fm-events";
    license = lib.licenses.gpl3Plus;
  };
}

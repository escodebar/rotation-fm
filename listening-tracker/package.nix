{
  lib,
  python3Packages,
}:
python3Packages.buildPythonApplication {
  pname = "rotation-fm-listening-tracker";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./oldaq ./tests];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [python3Packages.python-mpd2];

  pythonImportsCheck = ["oldaq.music.listening_tracker"];
  nativeCheckInputs = [python3Packages.pytestCheckHook];

  meta = {
    description = "Follows MPD and records what is listened to";
    license = lib.licenses.gpl3Plus;
    mainProgram = "listening-tracker";
  };
}

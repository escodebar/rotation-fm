{
  lib,
  python3Packages,
}:
python3Packages.buildPythonApplication {
  pname = "rotation-fm-listening-history";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./oldaq ./tests];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [];

  pythonImportsCheck = ["oldaq.music.listening_history"];
  nativeCheckInputs = [python3Packages.pytestCheckHook];

  meta = {
    description = "Stores listening events and serves them over HTTP";
    license = lib.licenses.gpl3Plus;
    mainProgram = "listening-history";
  };
}

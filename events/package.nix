{
  lib,
  python3Packages,
}:
python3Packages.buildPythonPackage {
  pname = "oldaq-music-events"; # a library: named as its Python project
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./oldaq ./tests];
  };

  build-system = [python3Packages.hatchling];

  pythonImportsCheck = ["oldaq.music.events"];
  nativeCheckInputs = [python3Packages.pytestCheckHook];

  meta = {
    description = "Each application's own log of what it did";
    license = lib.licenses.gpl3Plus;
  };
}

{
  lib,
  python3Packages,
  dj,
}:
python3Packages.buildPythonApplication {
  pname = "rotation-fm-telegram-bot";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./oldaq ./tests];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [python3Packages.python-telegram-bot];

  # Every action runs dj.
  makeWrapperArgs = ["--prefix" "PATH" ":" (lib.makeBinPath [dj])];

  pythonImportsCheck = ["oldaq.music.telegram_bot"];
  nativeCheckInputs = [python3Packages.pytestCheckHook];

  meta = {
    description = "Telegram bot to control the music from a phone";
    license = lib.licenses.gpl3Plus;
    mainProgram = "telegram-bot";
  };
}

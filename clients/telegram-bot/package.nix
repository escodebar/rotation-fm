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
    fileset = lib.fileset.unions [./pyproject.toml ./oldaq];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [];

  # Every action runs dj.
  makeWrapperArgs = ["--prefix" "PATH" ":" (lib.makeBinPath [dj])];

  pythonImportsCheck = ["oldaq.music.telegram_bot"];

  meta = {
    description = "Telegram bot to control the music from a phone";
    license = lib.licenses.gpl3Plus;
    mainProgram = "telegram-bot";
  };
}

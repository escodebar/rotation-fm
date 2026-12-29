{
  lib,
  python3Packages,
  dj,
  librarian,
  curator,
  events,
  nats-server,
}:
python3Packages.buildPythonApplication {
  pname = "rotation-fm-telegram-bot";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./rotation_fm ./tests];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [python3Packages.python-telegram-bot events];

  # The music goes through dj, the library through the librarian; the
  # numbers come from the curator.
  makeWrapperArgs = ["--prefix" "PATH" ":" (lib.makeBinPath [dj librarian curator])];

  pythonImportsCheck = ["rotation_fm.telegram_bot"];
  # The tests run against the real thing (NATS, MPD), not the fakes: see docs/development.md.
  preCheck = "export ROTATION_FM_TESTS=real";
  nativeCheckInputs = [python3Packages.pytestCheckHook nats-server];

  meta = {
    description = "Telegram bot to control the music from a phone";
    license = lib.licenses.gpl3Plus;
    mainProgram = "telegram-bot";
  };
}

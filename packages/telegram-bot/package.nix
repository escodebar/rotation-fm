{
  lib,
  python3Packages,
  makeFontsConf,
  inter,
  dj,
  librarian,
  curator,
  events,
  nats-server,
}: let
  # The record the player shows without a cover is lettered in Inter.
  fonts = makeFontsConf {fontDirectories = [inter];};
in
python3Packages.buildPythonApplication {
  pname = "rotation-fm-telegram-bot";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [./pyproject.toml ./rotation_fm ./tests];
  };

  build-system = [python3Packages.hatchling];
  dependencies = [python3Packages.python-telegram-bot python3Packages.cairosvg python3Packages.pillow events];

  # The music goes through dj, the library through the librarian; the
  # numbers come from the curator.
  makeWrapperArgs = [
    "--prefix" "PATH" ":" (lib.makeBinPath [dj librarian curator])
    "--set" "FONTCONFIG_FILE" fonts
  ];

  pythonImportsCheck = ["rotation_fm.telegram_bot"];
  nativeCheckInputs = [python3Packages.pytestCheckHook nats-server];
  preCheck = "export FONTCONFIG_FILE=${fonts}";

  meta = {
    description = "Telegram bot to control the music from a phone";
    license = lib.licenses.gpl3Plus;
    mainProgram = "telegram-bot";
  };
}

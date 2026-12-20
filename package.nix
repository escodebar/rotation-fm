{
  lib,
  stdenv,
  python3Packages,
  ffmpeg,
  mpd,
}:
python3Packages.buildPythonApplication {
  pname = "smart-playlists";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [
      ./pyproject.toml
      ./README.md
      ./src
      ./tests
    ];
  };

  build-system = [python3Packages.hatchling];

  dependencies = with python3Packages; [
    docopt-ng
    python-mpd2
  ];

  # The end-to-end tests start a real MPD; they are skipped where it is missing.
  nativeCheckInputs =
    [python3Packages.pytestCheckHook]
    ++ lib.optionals stdenv.hostPlatform.isLinux [
      ffmpeg
      mpd
    ];

  pythonImportsCheck = ["smart_playlists"];

  meta = {
    description = "Album-based smart playlists for MPD";
    homepage = "https://github.com/escodebar/smart-playlists";
    mainProgram = "smart-playlists";
  };
}

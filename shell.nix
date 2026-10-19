{pkgs, ...}: let
  python = pkgs.python3.withPackages (ps: [
    ps.beets-minimal
    ps.factory-boy
    ps.pytest
  ]);
in
  pkgs.mkShell {
    packages = [
      python
    ];
    shellHook = ''
      PROJECT_ROOT=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
      export PYTHONPATH="$PROJECT_ROOT/src:$PYTHONPATH"
    '';
  }

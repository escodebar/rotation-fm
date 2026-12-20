{pkgs, ...}: let
  python =
    pkgs.python3.withPackages (ps: [
    ]);
in
  pkgs.mkShell {
    packages = [
      python
    ];
  }

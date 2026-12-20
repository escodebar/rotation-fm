{
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    flake-parts.url = "github:hercules-ci/flake-parts";
  };

  outputs = inputs @ {flake-parts, ...}:
    flake-parts.lib.mkFlake {inherit inputs;} {
      systems = [
        "aarch64-darwin"
        "aarch64-linux"
        "x86_64-darwin"
        "x86_64-linux"
      ];
      perSystem = {pkgs, ...}: {
        packages = rec {
          smart-playlists = pkgs.callPackage ./package.nix {};
          default = smart-playlists;
        };
        devShells = rec {
          default = pkgs.callPackage ./shell.nix {};
        };
      };
    };
}

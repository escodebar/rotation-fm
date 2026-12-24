{
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    flake-parts.url = "github:hercules-ci/flake-parts";
  };

  outputs = inputs @ {flake-parts, ...}:
    flake-parts.lib.mkFlake {inherit inputs;} {
      flake.homeManagerModules = rec {
        rotation-fm = import ./home-manager/module.nix {inherit (inputs.self) packages;};
        default = rotation-fm;
      };
      systems = [
        "aarch64-darwin"
        "aarch64-linux"
        "x86_64-darwin"
        "x86_64-linux"
      ];
      perSystem = {
        config,
        pkgs,
        ...
      }: {
        packages = rec {
          listening-history = pkgs.callPackage ./listening-history/package.nix {};
          listening-tracker = pkgs.callPackage ./listening-tracker/package.nix {};
          playlist-generator = pkgs.callPackage ./playlist-generator/package.nix {};
          music-library = pkgs.callPackage ./music-library/package.nix {};
          dj = pkgs.callPackage ./clients/dj/package.nix {
            inherit playlist-generator music-library;
          };
          telegram-bot = pkgs.callPackage ./clients/telegram-bot/package.nix {inherit dj;};
        };
        # nix flake check: every package builds and its tests pass, and the
        # whole system behaves as its features describe.
        checks =
          config.packages
          // {
            features = pkgs.callPackage ./features/check.nix {inherit (config.packages) listening-history listening-tracker playlist-generator music-library dj telegram-bot;};
          };
        devShells = rec {
          default = pkgs.callPackage ./shell.nix {};
        };
      };
    };
}

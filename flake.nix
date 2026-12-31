{
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    flake-parts.url = "github:hercules-ci/flake-parts";
    # For the NixOS module's check; your system's home-manager is used otherwise.
    home-manager = {
      url = "github:nix-community/home-manager";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = inputs @ {flake-parts, ...}:
    flake-parts.lib.mkFlake {inherit inputs;} {
      flake.homeManagerModules = rec {
        rotation-fm = import ./modules/home-manager/module.nix {inherit (inputs.self) packages;};
        default = rotation-fm;
      };
      flake.nixosModules = rec {
        rotation-fm = import ./modules/nixos/module.nix {homeManagerModule = inputs.self.homeManagerModules.rotation-fm;};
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
        lib,
        pkgs,
        system,
        ...
      }: {
        packages = rec {
          events = pkgs.callPackage ./packages/events/package.nix {};
          mpd-tracker = pkgs.callPackage ./packages/mpd-tracker/package.nix {inherit events;};
          airplay-tracker = pkgs.callPackage ./packages/airplay-tracker/package.nix {inherit events;};
          curator = pkgs.callPackage ./packages/curator/package.nix {inherit events;};
          librarian = pkgs.callPackage ./packages/librarian/package.nix {inherit events;};
          dj = pkgs.callPackage ./packages/dj/package.nix {
            inherit curator events;
          };
          telegram-bot = pkgs.callPackage ./packages/telegram-bot/package.nix {inherit dj librarian curator events;};
        };
        # nix flake check: every package builds and its tests pass, and the
        # whole system behaves as its features describe.
        checks =
          config.packages
          // {
            features = pkgs.callPackage ./features/check.nix {inherit (config.packages) events mpd-tracker curator librarian dj telegram-bot;};
          }
          // lib.optionalAttrs (system == "x86_64-linux") {
            nixos-module = pkgs.callPackage ./modules/nixos/check.nix {
              inherit (inputs.nixpkgs.lib) nixosSystem;
              modules = [inputs.home-manager.nixosModules.home-manager inputs.self.nixosModules.default];
            };
            share = pkgs.callPackage ./modules/nixos/share-check.nix {
              inherit (inputs.nixpkgs.lib) nixosSystem;
              modules = [inputs.home-manager.nixosModules.home-manager inputs.self.nixosModules.default];
            };
          };
        devShells = rec {
          default = pkgs.callPackage ./shell.nix {};
        };
      };
    };
}

{
  description = "freelancer toolbox";

  inputs = {
    nixpkgs.url = "git+https://github.com/NixOS/nixpkgs?shallow=1&ref=nixpkgs-unstable";
  };

  outputs =
    {
      self,
      nixpkgs,
    }:
    let
      inherit (nixpkgs) lib;
      systems = [
        "x86_64-linux"
        "aarch64-darwin"
      ];
      forAllSystems =
        f:
        lib.genAttrs systems (
          system:
          f rec {
            pkgs = nixpkgs.legacyPackages.${system};
            toolbox = pkgs.callPackage ./nix/packages { };
            treefmt = pkgs.treefmt.withConfig (import ./nix/treefmt.nix { inherit toolbox; });
          }
        );
    in
    {
      packages = forAllSystems (
        { pkgs, toolbox, ... }:
        lib.filterAttrs (
          _: v: lib.isDerivation v && lib.meta.availableOn pkgs.stdenv.hostPlatform v
        ) toolbox
        // {
          default = toolbox.harvest-exporter;
        }
      );

      formatter = forAllSystems ({ treefmt, ... }: treefmt);

      checks = forAllSystems (
        { treefmt, ... }@args:
        self.packages.${args.pkgs.stdenv.hostPlatform.system}
        // {
          formatting = treefmt.check self;
          devshell = self.devShells.${args.pkgs.stdenv.hostPlatform.system}.default;
        }
      );

      devShells = forAllSystems (
        {
          pkgs,
          toolbox,
          treefmt,
        }:
        {
          default = pkgs.callPackage ./nix/devshell.nix {
            inherit toolbox;
            formatter = treefmt;
          };
        }
      );
    };
}

{
  description = "Personal Nix package collection";

  inputs.nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      inherit (nixpkgs) lib;

      systems = [
        "aarch64-darwin"
        "x86_64-linux"
      ];
      eachSystem = f: lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});

      # Every directory in pkgs/ with a package.nix is a package
      packageFiles = lib.mapAttrs (name: _: ./pkgs + "/${name}/package.nix") (
        lib.filterAttrs (
          name: type: type == "directory" && builtins.pathExists (./pkgs + "/${name}/package.nix")
        ) (builtins.readDir ./pkgs)
      );

      # Every package is called from one scope, so packages can depend on each other by
      # argument name (the same way `callPackage` works in nixpkgs).
      allPackagesFor =
        pkgs:
        let
          scope = lib.makeScope pkgs.newScope (
            self: lib.mapAttrs (_: file: self.callPackage file { }) packageFiles
          );
        in
        lib.genAttrs (lib.attrNames packageFiles) (name: scope.${name});

      packagesFor =
        pkgs:
        lib.filterAttrs (_: package: lib.meta.availableOn pkgs.stdenv.hostPlatform package) (
          allPackagesFor pkgs
        );
    in
    {
      packages = eachSystem packagesFor;

      # The attribute names must not depend on `final`, so packages are not filtered by platform
      overlays.default = final: _prev: allPackagesFor final;

      formatter = eachSystem (pkgs: pkgs.nixfmt-tree);

      checks = eachSystem (
        pkgs:
        self.packages.${pkgs.stdenv.hostPlatform.system}
        // {
          # Non-default variants of a package are built here instead of being separate packages
          t3code-nightly = self.packages.${pkgs.stdenv.hostPlatform.system}.t3code.override {
            channel = "nightly";
          };

          formatting = pkgs.runCommand "formatting" { nativeBuildInputs = [ pkgs.nixfmt ]; } ''
            nixfmt --check $(find ${self} -name '*.nix')
            touch $out
          '';
        }
      );

      apps = eachSystem (pkgs: {
        update = {
          type = "app";
          program = lib.getExe (
            pkgs.writeShellApplication {
              name = "update";
              runtimeInputs = [
                pkgs.git
                pkgs.nix
                pkgs.python3
              ];
              text = ''exec python3 ${./scripts/update.py} "$@"'';
            }
          );
        };
      });

      devShells = eachSystem (pkgs: {
        default = pkgs.mkShell {
          packages = [
            pkgs.nixfmt
            pkgs.python3
          ];
        };
      });
    };
}

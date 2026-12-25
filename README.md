# nix-packages

A personal Nix package collection, modelled on [nixpkgs](https://github.com/NixOS/nixpkgs): one `package.nix` per package,
called with `callPackage` and discovered automatically (`pkgs/<name>/package.nix`).

| Package | Description | Systems |
| --- | --- | --- |
| `opencode` | OpenCode CLI (prebuilt release) | aarch64-darwin, x86_64-linux |
| `opencode-desktop` | OpenCode desktop app (prebuilt dmg) | aarch64-darwin |
| `t3code` | T3 Code, stable release by default; `channel = "nightly"` selects the nightly | aarch64-darwin, x86_64-linux |

On macOS `t3code` is the signed desktop app; on Linux it is the headless `t3` server.

## Usage

As an overlay, so the packages replace the nixpkgs ones of the same name:

```nix
{
  inputs.nix-packages.url = "github:floydspace/nix-packages";
  # nixpkgs.overlays = [ inputs.nix-packages.overlays.default ];
}
```

Or directly:

```sh
nix run github:floydspace/nix-packages#opencode
```

The nightly channel of T3 Code is a parameter of the package:

```nix
pkgs.t3code.override { channel = "nightly"; }
```

## Adding a package

1. Create `pkgs/<name>/package.nix`. It is called with `callPackage`, so it may take other packages of this collection by name.
2. For release binaries, keep the version and hashes in a `hashes.json` next to it and
   register the package in `scripts/update.py`.
3. Run `nix flake check`. It verifies formatting and that the package evaluates.

## Updating

```sh
nix run .#update                 # all packages
nix run .#update -- opencode     # one package
```

The `update` workflow does the same every few hours and opens a pull request when a
package has a new release. GitHub automatically merges it after the required Linux and
macOS checks pass. The workflow uses `PUSH_TOKEN` to create the pull request and trigger
its checks; the token needs permission to write repository contents and pull requests.
The T3 Code package holds both channels in one `hashes.json`.

## Development

```sh
nix fmt            # format
nix flake check    # evaluate everything and check formatting
nix build .#opencode
```

## License

[MIT](LICENSE)

# nix-packages

A personal Nix package collection, modelled on [nixpkgs](https://github.com/NixOS/nixpkgs): one `package.nix` per package,
called with `callPackage` and discovered automatically (`pkgs/<name>/package.nix`).

| Package | Description | Systems |
| --- | --- | --- |
| `opencode` | OpenCode CLI (prebuilt release) | aarch64-darwin, x86_64-linux |
| `opencode-desktop` | OpenCode desktop app (prebuilt dmg) | aarch64-darwin |
| `t3code` | T3 Code, stable release by default; `channel = "nightly"` selects the nightly | aarch64-darwin, x86_64-linux |
| `t3code-captains` | Captains custom frontend for T3 Code | aarch64-darwin |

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

`pkgs.t3code-captains` provides the static frontend bundle for T3 Code's custom frontend setting. Its T3 Code version follows `pkgs.t3code`; the package selects the newest pinned Captains frontend that does not exceed that version. Point T3 Code's `customFrontend.directory` setting at `${pkgs.t3code-captains}/share/t3code-captains` to use it.

The scheduled Ubuntu updater checks Captains for patches matching the current stable and nightly T3 releases and adds a pin to `hashes.json` for each new one, keeping older pins as fallbacks when a patch is unavailable. A pin is refreshed only when its patch or the Captains components change, and a Captains failure is reported as a warning without blocking other package updates. CI checks the stable and nightly frontend selections on macOS. When Captains has no patch for a T3 release, the updater reuses the newest earlier patch as is if it applies, or regenerates it with a git merge into `pkgs/t3code-captains/patches/`. Repatched nightly pins, and their local patches, are dropped once a newer nightly has an official patch; pins for official patches are kept. Run `nix run .#update -- t3code-captains` to update only the Captains pins.

## Public binary cache

The check workflow builds the Captains pnpm dependency archives in its macOS job and publishes them to the public `floydspace` Cachix cache on pushes to `main` and on pull requests from branches of this repository. Publishing needs a push token in the `CACHIX_AUTH_TOKEN` repository secret and is skipped while the secret is unset. Pull requests from forks never receive the write token, so they only read from the cache.

To keep the archive small, it contains only the packages for Apple silicon and leaves out the workspace root's dev tooling, which the web build does not use. See `pkgs/t3code-captains/pnpm-deps.nix`.

Consumers can run `cachix use floydspace` once to configure the public substituter and signing key; no local read secret is needed. The pnpm dependency archive is a fixed-output build input and can be reused across Nixpkgs revisions when its hash stays the same. The frontend itself is not published to this cache: Nix builds it locally when no matching output is already available in the local store or another configured cache.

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

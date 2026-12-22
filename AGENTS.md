# AGENTS.md

A Nix flake with a personal package collection.

- Packages live in `pkgs/<name>/package.nix`; the flake discovers them automatically.
  Do not list packages in `flake.nix`.
- Release-binary packages keep version and hashes in `hashes.json`; do not edit it by hand,
  run `nix run .#update` (`scripts/update.py`) instead. New packages must be registered there.
- Format with `nix fmt` (nixfmt). Use 2-space indentation.
- Validate with `nix flake check`; build with `nix build .#<name>`.
- Commit with conventional prefixes (`feat:`, `fix:`, `chore:`, `refactor:`, `docs:`).

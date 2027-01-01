{
  lib,
  applyPatches,
  fetchPnpmDeps,
  jq,
  pnpm_12,
}:
# Shared by package.nix and scripts/update.py, so the updater hashes exactly what the package fetches.
{
  version,
  source,
  hash ? lib.fakeHash,
}:
let
  pnpmWorkspaces = [ "@t3tools/web..." ];

  # The web build does not use the workspace root's tooling (tsgo, knip, ...), which alone is
  # more than half of the dependency archive. Drop the root's dev dependencies from the manifest
  # and the lockfile so that they are neither fetched nor installed.
  src = applyPatches {
    name = "t3code-source-${version}";
    src = source;
    nativeBuildInputs = [ jq ];
    postPatch = ''
      jq 'del(.devDependencies)' package.json > package.json.new
      mv package.json.new package.json

      awk '
        pending {
          pending = 0
          if ($0 == "    devDependencies:") { skip = 1; print "  .: {}"; next }
          print held
        }
        skip { if ($0 == "") { skip = 0; print } ; next }
        $0 == "  .:" { held = $0; pending = 1; next }
        { print }
      ' pnpm-lock.yaml > pnpm-lock.yaml.new
      mv pnpm-lock.yaml.new pnpm-lock.yaml
      grep -qx '  \.: {}' pnpm-lock.yaml
    '';
  };

  pnpmDeps =
    (fetchPnpmDeps {
      pname = "t3code-captains";
      inherit version src pnpmWorkspaces;
      pnpm = pnpm_12;
      fetcherVersion = 5;
      # The frontend is only built for Apple silicon, so skip the binaries of every other
      # platform. The fetcher forces all of them by default, about 4 GB of the 5.4 GB unpacked.
      prePnpmInstall = ''
        export pnpm_config_force_ignores_platform=false
        cat >> pnpm-workspace.yaml <<'EOF'

        supportedArchitectures:
          os:
            - darwin
          cpu:
            - arm64
        EOF
      '';
      inherit hash;
    }).overrideAttrs
      (old: {
        # `--force` installs the optional dependencies of every platform
        installPhase = builtins.replaceStrings [ ''"--force"'' ] [ "" ] old.installPhase;
      });
in
{
  inherit src pnpmDeps pnpmWorkspaces;
}

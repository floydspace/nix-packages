{
  lib,
  stdenvNoCC,
  fetchFromGitHub,
  fetchPnpmDeps,
  git,
  nodejs_26,
  pnpm_12,
  pnpmConfigHook,
  t3code,
}:
let
  desktopVersion = lib.removePrefix "v" t3code.version;
  pins = lib.importJSON ./hashes.json;
  # A release sorts after nightlies with the same base version.
  sortVersion = version: if lib.hasInfix "-" version then version else "${version}-release";
  newer = a: b: lib.versionOlder (sortVersion b) (sortVersion a);
  version =
    lib.findFirst (candidate: !(newer candidate desktopVersion))
      (throw "t3code-captains: no pinned frontend for T3 Code ${desktopVersion} or earlier.")
      (lib.sort newer (builtins.attrNames pins));
  pin = pins.${version};
  captains = fetchFromGitHub {
    owner = "SoulSniper-V2";
    repo = "captains";
    rev = pin.captainsRev;
    hash = pin.captainsHash;
  };
  source = fetchFromGitHub {
    owner = "pingdotgg";
    repo = "t3code";
    tag = "v${version}";
    hash = pin.sourceHash;
  };
  pnpmWorkspaces = [ "@t3tools/web..." ];
  pnpmDeps = fetchPnpmDeps {
    pname = "t3code-captains";
    inherit version pnpmWorkspaces;
    src = source;
    pnpm = pnpm_12;
    fetcherVersion = 5;
    hash = pin.depsHash;
  };
  patch =
    if pin.localPatch or false then
      ./patches/${version}.patch
    else
      "${captains}/src/patches/${pin.patchVersion or version}.patch";
in
lib.warnIf (version != desktopVersion)
  "t3code-captains: using the pinned frontend for ${version} with T3 Code ${desktopVersion}."
  (
    stdenvNoCC.mkDerivation {
      pname = "t3code-captains";
      inherit version;
      src = source;

      nativeBuildInputs = [
        git
        nodejs_26
        pnpm_12
        pnpmConfigHook
      ];

      inherit pnpmWorkspaces pnpmDeps;
      passthru = { inherit pnpmDeps; };

      postPatch = ''
        cp -R ${captains}/src/captains apps/web/src/components/
        chmod -R u+w apps/web/src/components/captains
        git apply ${patch}
      '';

      env = {
        APP_VERSION = version;
        T3CODE_WEB_SOURCEMAP = "0";
      };

      # Build only the patched web workspace; T3 Code loads this static bundle as its custom frontend.
      buildPhase = ''
        runHook preBuild
        pnpm --filter @t3tools/web run build
        runHook postBuild
      '';

      installPhase = ''
        runHook preInstall
        test -s apps/web/dist/index.html
        mkdir -p "$out/share/t3code-captains"
        cp -R apps/web/dist/. "$out/share/t3code-captains/"
        install -Dm644 ${captains}/LICENSE "$out/share/doc/t3code-captains/LICENSE"
        runHook postInstall
      '';

      meta = {
        description = "Captains custom frontend for T3 Code";
        homepage = "https://github.com/SoulSniper-V2/captains";
        license = lib.licenses.mit;
        platforms = [ "aarch64-darwin" ];
      };
    }
  )

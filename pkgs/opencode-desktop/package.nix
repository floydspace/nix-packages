{
  lib,
  stdenvNoCC,
  fetchurl,
  _7zz,
  makeBinaryWrapper,
}:

let
  data = lib.importJSON ./hashes.json;
  inherit (data) version;

  assets = {
    aarch64-darwin = "opencode-desktop-mac-arm64.dmg";
  };

  inherit (stdenvNoCC.hostPlatform) system;
  asset = assets.${system} or (throw "opencode-desktop: unsupported system ${system}");
in
stdenvNoCC.mkDerivation {
  pname = "opencode-desktop";
  inherit version;

  src = fetchurl {
    url = "https://github.com/anomalyco/opencode/releases/download/v${version}/${asset}";
    hash = data.hashes.${system};
  };

  # Since 2.6.0 the dmg is APFS, which undmg cannot unpack
  nativeBuildInputs = [
    _7zz
    makeBinaryWrapper
  ];

  unpackPhase = ''
    runHook preUnpack
    7zz x -snld -y $src
    runHook postUnpack
  '';

  sourceRoot = ".";

  installPhase = ''
    runHook preInstall
    mkdir -p $out/Applications $out/bin
    cp -R *.app $out/Applications/
    makeWrapper $out/Applications/OpenCode.app/Contents/MacOS/OpenCode $out/bin/opencode-desktop
    runHook postInstall
  '';

  # The app is signed and notarized; do not let fixup modify the bundle
  dontFixup = true;

  meta = {
    description = "AI coding agent built for the terminal (desktop app)";
    homepage = "https://opencode.ai";
    changelog = "https://github.com/anomalyco/opencode/releases/tag/v${version}";
    license = lib.licenses.mit;
    sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
    platforms = builtins.attrNames assets;
    mainProgram = "opencode-desktop";
  };
}

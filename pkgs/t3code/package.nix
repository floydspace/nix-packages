{
  lib,
  stdenv,
  stdenvNoCC,
  fetchurl,
  undmg,
  installShellFiles,
  autoPatchelfHook,
  makeBinaryWrapper,
  gh,
  git,
  codex,
  cloudflared,
  # "stable" or "nightly": selects the entry in hashes.json
  channel ? "stable",
}:

let
  data = (lib.importJSON ./hashes.json).${channel};
  inherit (data) version;

  assets = {
    aarch64-darwin = {
      file = "T3-Code-${version}-arm64.dmg";
    };
    x86_64-linux = {
      file = "t3-${version}-linux-x64.tar.gz";
      resourceMonitor = "linux-x64";
    };
  };

  inherit (stdenvNoCC.hostPlatform) system isDarwin;
  asset = assets.${system} or (throw "t3code: unsupported system ${system}");
in
stdenvNoCC.mkDerivation (
  {
    pname = if channel == "stable" then "t3code" else "t3code-${channel}";
    inherit version;

    src = fetchurl {
      url = "https://github.com/pingdotgg/t3code/releases/download/v${version}/${asset.file}";
      hash = data.hashes.${system};
    };

    meta = {
      description = "Minimal web GUI for coding agents";
      homepage = "https://t3.codes";
      downloadPage = "https://t3.codes/download";
      changelog = "https://github.com/pingdotgg/t3code/releases/tag/v${version}";
      license = lib.licenses.mit;
      sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
      platforms = builtins.attrNames assets;
    }
    // lib.optionalAttrs (!isDarwin) {
      mainProgram = "t3";
    };
  }
  // (
    if isDarwin then
      {
        nativeBuildInputs = [
          undmg
          installShellFiles
        ];

        sourceRoot = ".";

        installPhase = ''
          runHook preInstall
          mkdir -p $out/Applications
          cp -R *.app $out/Applications/
          runHook postInstall
        '';

        # The app bundles the t3 CLI; run it as plain Node to generate the completions
        postInstall = ''
          export HOME=$(mktemp -d)
          app="$(echo $PWD/*.app)"
          for shell in bash fish zsh; do
            ELECTRON_RUN_AS_NODE=1 "$app/Contents/MacOS/"* \
              "$app/Contents/Resources/app.asar/apps/server/dist/bin.mjs" --completions "$shell" > "$shell.completion"
            installShellCompletion --cmd t3 --"$shell" "$shell.completion"
          done
        '';

        # The app is signed; do not let fixup modify the bundle
        dontFixup = true;
      }
    else
      {
        nativeBuildInputs = [
          autoPatchelfHook
          makeBinaryWrapper
        ];

        buildInputs = [ stdenv.cc.cc.lib ];

        # The tarball also vendors musl and other-platform prebuilds
        autoPatchelfIgnoreMissingDeps = true;

        # t3 finds client/ and node_modules/ next to itself, so keep the tree intact
        unpackPhase = ''
          runHook preUnpack
          mkdir src
          tar xzf $src -C src --strip-components=1
          runHook postUnpack
        '';

        sourceRoot = "src";

        installPhase = ''
          runHook preInstall

          mkdir -p $out/libexec $out/bin
          cp -r . $out/libexec/t3code

          makeWrapper $out/libexec/t3code/t3 $out/bin/t3 \
            --prefix PATH : ${
              lib.makeBinPath [
                gh
                git
                codex
              ]
            } \
            --set-default T3CODE_CLOUDFLARED_PATH ${lib.getExe cloudflared} \
            --set-default T3CODE_TELEMETRY_ENABLED false \
            --set-default T3CODE_RESOURCE_MONITOR_PATH $out/libexec/t3code/resource-monitor/${asset.resourceMonitor}/t3-resource-monitor

          runHook postInstall
        '';

        dontStrip = true;
      }
  )
)

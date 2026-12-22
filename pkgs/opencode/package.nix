{
  lib,
  stdenvNoCC,
  fetchurl,
  unzip,
  installShellFiles,
  makeBinaryWrapper,
  autoPatchelfHook,
  stdenv,
  ripgrep,
  sysctl,
  wayland,
  versionCheckHook,
  writableTmpDirAsHomeHook,
}:

let
  data = lib.importJSON ./hashes.json;
  inherit (data) version;

  assets = {
    aarch64-darwin = "opencode-darwin-arm64.zip";
    x86_64-linux = "opencode-linux-x64.tar.gz";
  };

  inherit (stdenvNoCC.hostPlatform) system isDarwin;
  asset = assets.${system} or (throw "opencode: unsupported system ${system}");
in
stdenvNoCC.mkDerivation {
  pname = "opencode";
  inherit version;

  src = fetchurl {
    url = "https://github.com/anomalyco/opencode/releases/download/v${version}/${asset}";
    hash = data.hashes.${system};
  };

  nativeBuildInputs = [
    unzip
    installShellFiles
    makeBinaryWrapper
  ]
  ++ lib.optionals (!isDarwin) [ autoPatchelfHook ];

  buildInputs = lib.optionals (!isDarwin) [ stdenv.cc.cc.lib ];

  unpackPhase = ''
    runHook preUnpack
    mkdir src
    ${if isDarwin then "unzip $src -d src" else "tar xzf $src -C src"}
    runHook postUnpack
  '';

  sourceRoot = "src";

  installPhase = ''
    runHook preInstall
    install -Dm755 opencode $out/bin/opencode
    wrapProgram $out/bin/opencode \
      --set OPENCODE_DISABLE_AUTOUPDATE true \
      --suffix PATH : ${lib.makeBinPath [ ripgrep ]} \
      ${
        if isDarwin then
          "--prefix PATH : ${lib.makeBinPath [ sysctl ]}"
        else
          "--prefix LD_LIBRARY_PATH : ${
            lib.makeLibraryPath [
              stdenv.cc.cc
              wayland
            ]
          }"
      }
    runHook postInstall
  '';

  # Completions run the binary at build time, which fails in the Linux sandbox
  postInstall =
    lib.optionalString (isDarwin && stdenvNoCC.buildPlatform.canExecute stdenvNoCC.hostPlatform)
      ''
        export HOME=$(mktemp -d)
        installShellCompletion --cmd opencode \
          --bash <($out/bin/opencode --completions bash) \
          --zsh <($out/bin/opencode --completions zsh) \
          --fish <($out/bin/opencode --completions fish)
      '';

  doInstallCheck = true;
  nativeInstallCheckInputs = [
    versionCheckHook
    writableTmpDirAsHomeHook
  ];
  versionCheckProgramArg = "--version";
  versionCheckKeepEnvironment = [
    "HOME"
    "OPENCODE_DISABLE_MODELS_FETCH"
  ];

  # The bun-compiled binary embeds its payload; stripping or fixup breaks it
  dontStrip = true;
  dontFixup = isDarwin;

  meta = {
    description = "AI coding agent built for the terminal";
    homepage = "https://opencode.ai";
    changelog = "https://github.com/anomalyco/opencode/releases/tag/v${version}";
    license = lib.licenses.mit;
    sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
    platforms = builtins.attrNames assets;
    mainProgram = "opencode";
  };
}

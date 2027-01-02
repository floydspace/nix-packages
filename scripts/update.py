#!/usr/bin/env python3
"""Update the version and hashes of the packages in pkgs/.

Usage: update.py [--dry-run] [package ...]
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Package:
    name: str
    directory: str
    repo: str
    prerelease: bool
    # Nix system -> release asset name; {version} is replaced by the version
    assets: dict[str, str]
    # Entry of hashes.json to update, or None when the file holds a single entry
    key: str | None = None
    updater: str = "release"


PACKAGES = [
    Package(
        name="opencode",
        directory="pkgs/opencode",
        repo="anomalyco/opencode",
        prerelease=False,
        assets={
            "aarch64-darwin": "opencode-darwin-arm64.zip",
            "x86_64-linux": "opencode-linux-x64.tar.gz",
        },
    ),
    Package(
        name="opencode-desktop",
        directory="pkgs/opencode-desktop",
        repo="anomalyco/opencode",
        prerelease=False,
        assets={"aarch64-darwin": "opencode-desktop-mac-arm64.dmg"},
    ),
    Package(
        name="t3code",
        directory="pkgs/t3code",
        repo="pingdotgg/t3code",
        prerelease=False,
        key="stable",
        assets={
            "aarch64-darwin": "T3-Code-{version}-arm64.dmg",
            "x86_64-linux": "t3-{version}-linux-x64.tar.gz",
        },
    ),
    Package(
        name="t3code-nightly",
        directory="pkgs/t3code",
        repo="pingdotgg/t3code",
        prerelease=True,
        key="nightly",
        assets={
            "aarch64-darwin": "T3-Code-{version}-arm64.dmg",
            "x86_64-linux": "t3-{version}-linux-x64.tar.gz",
        },
    ),
    Package(
        name="t3code-captains",
        directory="pkgs/t3code-captains",
        repo="SoulSniper-V2/captains",
        prerelease=False,
        assets={},
        updater="captains",
    ),
]


def github_token() -> str | None:
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        return token
    try:
        result = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, check=True
        )
        return result.stdout.strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


def latest_tag(repo: str, prerelease: bool) -> str:
    command = [
        "curl", "--fail", "--silent", "--show-error", "--location",
        "--retry", "3", "--max-time", "60",
        "--header", "Accept: application/vnd.github+json",
    ]
    token = github_token()
    if token:
        command += ["--header", f"Authorization: Bearer {token}"]
    command.append(f"https://api.github.com/repos/{repo}/releases?per_page=100")
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"{repo}: listing releases failed: {result.stderr}")
    for release in json.loads(result.stdout):
        if not release["draft"] and release["prerelease"] == prerelease:
            return release["tag_name"]
    raise SystemExit(f"{repo}: no matching release found")


def prefetch(url: str) -> str:
    # curl rather than `nix store prefetch-file`: it uses the system trust store, which
    # matters behind TLS-intercepting proxies
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "asset"
        download = subprocess.run(
            ["curl", "--fail", "--silent", "--show-error", "--location", "--retry", "3", "--output", str(target), url],
            capture_output=True,
            text=True,
        )
        if download.returncode != 0:
            raise SystemExit(f"download failed for {url}:\n{download.stderr}")
        result = subprocess.run(
            ["nix", "hash", "file", "--type", "sha256", "--sri", str(target)],
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()


def update(package: Package, root: Path, dry_run: bool) -> bool:
    if package.updater == "captains":
        # A third-party repository or a flaky dependency fetch must not block the other packages
        try:
            return update_captains(root, dry_run)
        except Exception as error:
            detail = getattr(error, "stderr", None) or ""
            print(f"::warning::{package.name}: update skipped: {error} {detail}".strip(), file=sys.stderr)
            return False

    path = root / package.directory / "hashes.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    entry = data.get(package.key, {}) if package.key else data

    tag = latest_tag(package.repo, package.prerelease)
    version = tag.removeprefix("v")
    if entry.get("version") == version:
        print(f"{package.name}: up to date ({version})")
        return False

    print(f"{package.name}: {entry.get('version', 'none')} -> {version}")
    hashes = {}
    for system, asset in package.assets.items():
        url = f"https://github.com/{package.repo}/releases/download/{tag}/{asset.format(version=version)}"
        hashes[system] = prefetch(url)

    entry = {"version": version, "hashes": hashes}
    if package.key:
        data[package.key] = entry
    else:
        data = entry

    if not dry_run:
        path.write_text(json.dumps(data, indent=2) + "\n")
    return True


def github_api(path: str) -> dict:
    command = [
        "curl", "--fail", "--silent", "--show-error", "--location",
        "--retry", "3", "--max-time", "60",
        "--header", "Accept: application/vnd.github+json",
    ]
    token = github_token()
    if token:
        command += ["--header", f"Authorization: Bearer {token}"]
    command.append(f"https://api.github.com/{path}")
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def captains_revision() -> tuple[str, dict[str, str]]:
    """Latest Captains commit and the git object id of every file and directory in it."""
    repo = "SoulSniper-V2/captains"
    info = github_api(f"repos/{repo}")
    commit = github_api(f"repos/{repo}/commits/{info['default_branch']}")
    revision = commit["sha"]
    tree = github_api(f"repos/{repo}/git/trees/{revision}?recursive=1")
    if tree.get("truncated"):
        raise RuntimeError("Captains repository tree was truncated")
    return revision, {item["path"]: item["sha"] for item in tree["tree"]}


def captains_patch_id(version: str, objects: dict[str, str]) -> str | None:
    """Identifies what a pin builds from Captains: its patch and the components it copies."""
    patch, components = objects.get(f"src/patches/{version}.patch"), objects.get("src/captains")
    if patch is None or components is None:
        return None
    return f"{components}:{patch}"


def version_key(version: str) -> tuple:
    """Orders T3 versions; a release sorts after nightlies of the same base version."""
    base, _, pre = version.partition("-")
    numbers = tuple(int(part) for part in base.split("."))
    if not pre:
        return numbers, 1, ()
    return numbers, 0, tuple(int(part) for part in pre.removeprefix("nightly.").split("."))


def git_in(directory: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    identity = ["-c", "user.name=updater", "-c", "user.email=updater@localhost", "-c", "commit.gpgsign=false"]
    return subprocess.run(["git", *identity, *args], cwd=directory, capture_output=True, text=True, check=check)


def download(url: str, output: Path) -> None:
    subprocess.run(
        ["curl", "--fail", "--silent", "--show-error", "--location", "--retry", "3", "--output", str(output), url],
        check=True,
    )


def extract_t3code(version: str, archive: Path, directory: Path) -> None:
    download(f"https://github.com/pingdotgg/t3code/archive/refs/tags/v{version}.tar.gz", archive)
    subprocess.run(["tar", "-xzf", str(archive), "--strip-components=1", "-C", str(directory)], check=True)


SIDEBAR = "apps/web/src/components/Sidebar.tsx"


def add_sidebar_copy(directory: Path) -> None:
    """Local patches edit a SidebarCaptains.tsx copy of T3 Code's sidebar, which the build makes first."""
    shutil.copyfile(directory / SIDEBAR, directory / SIDEBAR.replace("Sidebar.tsx", "SidebarCaptains.tsx"))


def rebase_patch(version: str, base: str, patch: Path, work: Path, local: bool = False) -> str | None:
    """Carries a patch written for T3 Code `base` over to `version` with a git merge; None on conflicts."""
    repo = work / "rebase"
    repo.mkdir(parents=True)
    git_in(repo, "init", "-q")
    extract_t3code(base, work / "base.tar.gz", repo)
    if local:
        add_sidebar_copy(repo)
    git_in(repo, "add", "-A")
    git_in(repo, "commit", "-qm", "base")
    if git_in(repo, "apply", str(patch), check=False).returncode != 0:
        return None
    git_in(repo, "add", "-A")
    git_in(repo, "commit", "-qm", "patched")
    patched = git_in(repo, "rev-parse", "HEAD").stdout.strip()
    git_in(repo, "checkout", "-q", "-b", "target", "HEAD~1")
    git_in(repo, "rm", "-rq", "--", ".")
    extract_t3code(version, work / "target.tar.gz", repo)
    if local:
        add_sidebar_copy(repo)
    git_in(repo, "add", "-A")
    git_in(repo, "commit", "-qm", "target")
    target = git_in(repo, "rev-parse", "HEAD").stdout.strip()
    if git_in(repo, "cherry-pick", patched, check=False).returncode != 0:
        return None
    return git_in(repo, "diff", target, "HEAD").stdout


def local_patches(directory: Path) -> dict[str, Path]:
    """Patches kept in this repository, by the version they were made for."""
    return {path.name.removesuffix(".patch"): path for path in directory.glob("*.patch")}


def find_repatch(
    version: str, revision: str, objects: dict[str, str], local: dict[str, Path] | None = None
) -> tuple[str, str, str | None] | None:
    """Adapts the newest earlier patch to `version`: (base version, id, patch text or None).

    Official Captains patches and local ones are both candidates. A patch is reused as is when it
    applies; otherwise its changes are merged onto this version's source, and the regenerated patch is
    returned. A local patch is always returned as text, since it is kept in this repository.
    Patches whose changes conflict are skipped.
    """
    components = objects.get("src/captains")
    local = local or {}
    prefix, suffix = "src/patches/", ".patch"
    official = [
        path[len(prefix) : -len(suffix)]
        for path in objects
        if path.startswith(prefix) and path.endswith(suffix) and "/" not in path[len(prefix) :]
    ]
    candidates = sorted({*official, *local}, key=version_key, reverse=True)
    candidates = [c for c in candidates if version_key(c) < version_key(version)][:3]
    if components is None or not candidates:
        return None
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        source = work / "source"
        source.mkdir()
        extract_t3code(version, work / "source.tar.gz", source)
        for candidate in candidates:
            patch = work / "candidate.patch"
            is_local = candidate in local
            if is_local:
                shutil.copyfile(local[candidate], patch)
                add_sidebar_copy(source)
                patch_id = f"{components}:{hashlib.sha1(patch.read_bytes()).hexdigest()}:repatched"
            else:
                download(f"https://raw.githubusercontent.com/SoulSniper-V2/captains/{revision}/{prefix}{candidate}{suffix}", patch)
                patch_id = f"{components}:{objects[prefix + candidate + suffix]}:repatched"
            if git_in(source, "apply", "--check", str(patch), check=False).returncode == 0:
                return candidate, patch_id, patch.read_text() if is_local else None
            rebased = rebase_patch(version, candidate, patch, work / f"rebase-{candidate}", is_local)
            if rebased:
                return candidate, patch_id, rebased
    return None


def prefetch_source(repo: str, rev: str) -> str:
    url = f"https://github.com/{repo}/archive/{rev}.tar.gz"
    with tempfile.TemporaryDirectory() as directory:
        archive = Path(directory) / "source.tar.gz"
        subprocess.run(
            ["curl", "--fail", "--silent", "--show-error", "--location", "--retry", "3", "--output", str(archive), url],
            check=True,
        )
        result = subprocess.run(
            ["nix", "store", "prefetch-file", "--json", "--unpack", "--name", "source", archive.as_uri()],
            capture_output=True, text=True, check=True,
        )
        return json.loads(result.stdout)["hash"]


def prefetch_pnpm_deps(root: Path, version: str, source_hash: str) -> str:
    # Evaluate against the flake's locked Nixpkgs, using the runner's native system.
    expr = f'''let
      flake = builtins.getFlake {json.dumps('git+' + root.as_uri())};
      pkgs = import flake.inputs.nixpkgs {{ system = builtins.currentSystem; }};
      source = pkgs.fetchFromGitHub {{
        owner = "pingdotgg"; repo = "t3code";
        tag = {json.dumps("v" + version)}; hash = {json.dumps(source_hash)};
      }};
    in (pkgs.callPackage (flake + "/pkgs/t3code-captains/pnpm-deps.nix") {{ }} {{
      version = {json.dumps(version)}; inherit source;
    }}).pnpmDeps'''
    result = subprocess.run(
        ["nix", "build", "--no-link", "--impure", "--expr", expr],
        capture_output=True, text=True,
    )
    matches = re.findall(
        r"hash mismatch in fixed-output derivation '[^'\n]*-t3code-captains-pnpm-deps\.drv':\s*\n"
        r"\s*specified: [^\n]+\n\s*got:\s*(sha256-[A-Za-z0-9+/=]+)",
        result.stderr,
    )
    if result.returncode == 0 or len(matches) != 1:
        raise RuntimeError(f"could not determine pnpm dependency hash for {version}:\n{result.stderr}")
    return matches[0]


def stale_nightly_pins(pins: dict[str, dict]) -> list[str]:
    """Repatched nightly pins older than the newest nightly pin.

    Pins for official patches and stable pins stay as fallbacks.
    """
    nightlies = sorted((v for v in pins if "-" in v), key=version_key, reverse=True)
    repatched = {"patchVersion", "localPatch"}
    return [v for v in nightlies[1:] if repatched & pins[v].keys()]


def update_captains(root: Path, dry_run: bool) -> bool:
    path = root / "pkgs/t3code-captains/hashes.json"
    pins = json.loads(path.read_text())
    t3_versions = json.loads((root / "pkgs/t3code/hashes.json").read_text())
    versions = [entry["version"] for entry in t3_versions.values()]
    revision, objects = captains_revision()
    ids = {v: captains_patch_id(v, objects) for v in dict.fromkeys(versions)}
    repatches: dict[str, tuple[str, str, str | None]] = {}
    local = local_patches(path.parent / "patches")
    for version, patch_id in ids.items():
        if patch_id is not None:
            continue
        if version in local and pins.get(version, {}).get("localPatch"):
            continue
        try:
            found = find_repatch(version, revision, objects, local)
        except (subprocess.CalledProcessError, OSError) as error:
            print(f"t3code-captains: could not look for a repatch for {version}: {error}", file=sys.stderr)
            found = None
        if found is None:
            print(f"t3code-captains: no patch for {version}; keeping fallback")
        else:
            repatches[version] = found
            ids[version] = found[1]
    pending = [v for v, patch_id in ids.items() if patch_id and pins.get(v, {}).get("captainsId") != patch_id]
    captains_hash = prefetch_source("SoulSniper-V2/captains", revision) if pending else ""
    for version in pending:
        pin = pins.get(version)
        action = "updated" if pin else "added"
        if pin is None:
            source_hash = prefetch_source("pingdotgg/t3code", f"v{version}")
            pin = {"sourceHash": source_hash, "depsHash": prefetch_pnpm_deps(root, version, source_hash)}
        pin = {k: v for k, v in pin.items() if k not in ("patchVersion", "localPatch")}
        local = path.parent / "patches" / f"{version}.patch"
        pins[version] = {**pin, "captainsRev": revision, "captainsHash": captains_hash, "captainsId": ids[version]}
        if version in repatches:
            base, _, regenerated = repatches[version]
            if regenerated is None:
                pins[version]["patchVersion"] = base
                print(f"t3code-captains: {action} {version} reusing patch {base} as is")
            else:
                pins[version]["localPatch"] = True
                print(f"t3code-captains: {action} {version} with patch {base} regenerated")
                if not dry_run:
                    local.parent.mkdir(exist_ok=True)
                    local.write_text(regenerated)
        else:
            print(f"t3code-captains: {action} patch for {version} at {revision}")
        if version not in repatches and not dry_run:
            local.unlink(missing_ok=True)
    stale = stale_nightly_pins(pins)
    for version in stale:
        print(f"t3code-captains: dropping repatched nightly pin {version}")
        del pins[version]
    if not pending and not stale:
        print("t3code-captains: up to date")
        return False
    if not dry_run:
        path.write_text(json.dumps(pins, indent=2) + "\n")
        for version in stale:
            (path.parent / "patches" / f"{version}.patch").unlink(missing_ok=True)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packages", nargs="*")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    root = Path(
        subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    )

    known = {package.name for package in PACKAGES}
    unknown = set(args.packages) - known
    if unknown:
        print(f"unknown packages: {', '.join(sorted(unknown))}", file=sys.stderr)
        return 1

    selected = [p for p in PACKAGES if not args.packages or p.name in args.packages]
    for package in selected:
        update(package, root, args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())

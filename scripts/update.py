#!/usr/bin/env python3
"""Update the version and hashes of the packages in pkgs/.

Usage: update.py [--dry-run] [package ...]
"""

import argparse
import json
import os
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

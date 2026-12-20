"""Publish the official stable USCE Flatpak builds as an OSTree remote."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import urlopen

APP = "io.github.ultrastar_ce.USCE"
ARCHES = ("x86_64", "aarch64")
RELEASES = "repos/UltraStar-CE/USCE/releases"
URL = "https://ultrastar-ce.github.io/flatpak-repo"
RUNTIME_REPO = "https://dl.flathub.org/repo/flathub.flatpakrepo"


def version(value):
    if not re.fullmatch(r"[0-9]{4}\.(?:[1-9]|1[0-2])\.[0-9]+", value):
        raise ValueError(f"Invalid stable USCE version: {value}")
    return tuple(map(int, value.split(".")))


def gh_asset(asset):
    return ["gh", "api", "-H", "Accept: application/octet-stream",
            f"{RELEASES}/assets/{int(asset['id'])}"]


def bundle_names(assets, tag):
    # Use one complete pair from this release. Prefer the stable download URLs.
    for suffix in ("", "-" + tag[1:]):
        names = [f"USCE-linux-flatpak-{arch}{suffix}.flatpak" for arch in ARCHES]
        if all(name in assets for name in names):
            return names
    return []


def collect(directory):
    directory.mkdir()
    pages = json.loads(subprocess.check_output(
        ["gh", "api", "--paginate", "--slurp", RELEASES]))
    candidates = []
    for release in (item for page in pages for item in page):
        tag = release["tag_name"]
        if release["draft"] or release["prerelease"] or not tag.startswith("v"):
            continue
        try:
            order = version(tag[1:])
        except ValueError:
            continue
        assets = {asset["name"]: asset for asset in release["assets"]}
        bundles = bundle_names(assets, tag)
        if bundles:
            candidates.append((order, release, assets, bundles))

    try:
        with urlopen(f"{URL}/release.txt", timeout=30) as response:
            installed = response.read(64).decode("ascii").strip()
    except HTTPError as error:
        if error.code != 404:
            raise
        installed = None

    if not candidates:
        return installed is None
    newest, release, assets, bundles = max(candidates, key=lambda item: item[0])
    if installed not in (None, "none") and newest <= version(installed):
        return False
    sums = subprocess.check_output(gh_asset(assets["SHA256SUMS"]), text=True)
    for arch, name in zip(ARCHES, bundles, strict=True):
        expected = re.findall(rf"^([a-fA-F0-9]{{64}})  {re.escape(name)}$", sums, re.M)
        path = directory / f"{arch}.flatpak"
        with path.open("wb") as target:
            subprocess.run(gh_asset(assets[name]), stdout=target, check=True)
        with path.open("rb") as source:
            actual = hashlib.file_digest(source, "sha256").hexdigest()
        if len(expected) != 1 or actual != expected[0].lower():
            raise ValueError(f"Release checksum mismatch for {name}")
    (directory / "release.json").write_text(json.dumps({
        "version": release["tag_name"][1:], "published_at": release["published_at"],
    }), encoding="utf-8")
    return True


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def install_files(site, key, url):
    homepage = "https://ultrastar-ce.github.io/flatpak/"
    gpg = base64.b64encode(key).decode("ascii")
    (site / "usce.flatpakrepo").write_text(
        f"[Flatpak Repo]\nTitle=UltraStar Community Edition\nUrl={url}\n"
        f"Homepage={homepage}\nDefaultBranch=stable\nGPGKey={gpg}\n", encoding="ascii")
    (site / "usce.flatpakref").write_text(
        f"[Flatpak Ref]\nTitle=UltraStar Community Edition\nName={APP}\n"
        f"Branch=stable\nIsRuntime=false\nUrl={url}\nSuggestRemoteName=usce\n"
        f"RuntimeRepo={RUNTIME_REPO}\nGPGKey={gpg}\n", encoding="ascii")
    (site / ".nojekyll").touch()
    (site / "index.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>USCE Flatpak repository</title>'
        f'<h1>USCE Flatpak repository</h1><a href="{homepage}">Installation instructions</a>\n',
        encoding="ascii")


def publish(bundles, site, fingerprint, arches=ARCHES, url=URL):
    if not re.fullmatch(r"[A-Fa-f0-9]{40}", fingerprint) or not os.environ.get("GNUPGHOME"):
        raise ValueError("Use an isolated GNUPGHOME and the full signing-key fingerprint")
    gpg = ["gpg", "--batch"]
    key = subprocess.check_output([*gpg, "--export", fingerprint])
    if not key:
        raise ValueError("Configured signing key is absent")
    signing = (f"--gpg-sign={fingerprint}", f"--gpg-homedir={os.environ['GNUPGHOME']}")
    run("ostree", f"--repo={site}", "init", "--mode=archive")
    release_file = bundles / "release.json"
    if release_file.exists():
        release = json.loads(release_file.read_text(encoding="utf-8"))
        version(release["version"])
        source = site.parent / "imported"
        run("ostree", f"--repo={source}", "init", "--mode=archive")
        for arch in arches:
            package = bundles / f"{arch}.flatpak"
            run("flatpak", "build-import-bundle", "--no-update-summary", str(source), str(package))
            refs = subprocess.check_output(["ostree", f"--repo={source}", "refs"], text=True).splitlines()
            app_refs = [ref for ref in refs if ref.startswith(f"app/{APP}/{arch}/")]
            if len(app_refs) != 1 or app_refs[0].rsplit("/", 1)[1] not in ("master", "stable"):
                raise ValueError(f"Unexpected application ref in {package}")
            run("flatpak", "build-commit-from", *signing, "--untrusted", "--no-update-summary",
                f"--src-repo={source}", f"--src-ref={app_refs[0]}",
                f"--timestamp={release['published_at']}", str(site), f"app/{APP}/{arch}/stable")
        (site / "release.txt").write_text(release["version"] + "\n", encoding="ascii")
    else:
        (site / "release.txt").write_text("none\n", encoding="ascii")
    run("flatpak", "build-update-repo", *signing, "--title=UltraStar Community Edition",
        "--default-branch=stable", "--no-summary-index", str(site))
    install_files(site, key, url)
    if sum(path.stat().st_size for path in site.rglob("*") if path.is_file()) > 900 * 1024**2:
        raise ValueError("Flatpak repository exceeds the GitHub Pages publication budget")


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "collect":
        if collect(Path(args[0])):
            print("publish=true")
    elif command == "publish":
        publish(Path(args[0]), Path(args[1]), args[2])
    else:
        raise ValueError(f"Unknown command: {command}")

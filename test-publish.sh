#!/usr/bin/env bash
set -euo pipefail
source_dir="$(cd "$(dirname "$0")" && pwd)"
PYTHONPATH="$source_dir" python3 -B - <<'PY'
from publish import bundle_names

tag = "v2026.12.1"
current = ["USCE-linux-flatpak-x86_64.flatpak", "USCE-linux-flatpak-aarch64.flatpak"]
legacy = [name.replace(".flatpak", "-2026.12.1.flatpak") for name in current]
assert bundle_names(current + legacy, tag) == current
assert bundle_names(legacy, tag) == legacy
assert not bundle_names([current[0], legacy[1]], tag)
assert not bundle_names(legacy, "v2026.12.2")
PY

fixture="$(mktemp -d)"
trap 'gpgconf --kill gpg-agent; rm -rf -- "$fixture"' EXIT
export GNUPGHOME="$fixture/gnupg"
export XDG_DATA_HOME="$fixture/data"
export XDG_CACHE_HOME="$fixture/cache"
export HOME="$fixture/home"
mkdir -m 700 "$GNUPGHOME"
gpg --batch --passphrase '' --quick-generate-key 'Flatpak publication test' ed25519 sign 1d
fingerprint="$(gpg --with-colons --list-secret-keys | awk -F: '$1=="fpr" { print $10; exit }')"
arch="$(flatpak --default-arch)"
app=io.github.ultrastar_ce.USCE
url="file://$fixture/live"
mkdir -p "$fixture/build/files/bin" "$fixture/build/export/share/applications"
cat >"$fixture/build/metadata" <<EOF
[Application]
name=$app
runtime=org.freedesktop.Platform/$arch/26.08
sdk=org.freedesktop.Sdk/$arch/26.08
command=usce
EOF
cat >"$fixture/build/export/share/applications/$app.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=USCE fixture
Exec=usce
EOF
for revision in 1 2; do
  mkdir -p "$fixture/v$revision/bundles"
  printf '#!/bin/sh\necho %s\n' "$revision" >"$fixture/build/files/bin/usce"
  chmod 755 "$fixture/build/files/bin/usce"
  flatpak build-export "$fixture/unsigned" "$fixture/build" master
  flatpak build-bundle "$fixture/unsigned" "$fixture/v$revision/bundles/$arch.flatpak" "$app" master
  printf '{"version":"2026.1.%s","published_at":"2026-01-0%sT12:00:00Z"}\n' "$revision" "$revision" \
    >"$fixture/v$revision/bundles/release.json"
  PYTHONPATH="$source_dir" python3 -B - "$fixture/v$revision" "$fingerprint" "$arch" "$url" <<'PY'
from pathlib import Path
import sys
from publish import publish

root = Path(sys.argv[1])
publish(root / "bundles", root / "site", sys.argv[2], (sys.argv[3],), sys.argv[4])
PY
done

ln -s "$fixture/v1/site" "$fixture/live"
flatpak install --user --noninteractive --no-deps --from "$fixture/live/usce.flatpakref"
origin="$(flatpak info --user --show-origin "$app")"
flatpak remotes --user --columns=name,url | grep -Eq "^$origin[[:space:]]+$url/?$"
grep -q 'echo 1$' "$(flatpak info --user --show-location "$app")/files/bin/usce"
ln -sfn "$fixture/v2/site" "$fixture/live"
flatpak update --user --noninteractive --no-deps "$app"
grep -q 'echo 2$' "$(flatpak info --user --show-location "$app")/files/bin/usce"
printf 'Verified signed installation and in-place update.\n'

export XDG_DATA_HOME="$fixture/bundle-user"
config="$HOME/.var/app/$app/config"
mkdir -p "$config"
printf 'saved setting\n' >"$config/settings.txt"
flatpak install --user --noninteractive --no-deps --bundle "$fixture/v1/bundles/$arch.flatpak"
flatpak uninstall --user --noninteractive "$app"
flatpak install --user --noninteractive --no-deps --from "$fixture/live/usce.flatpakref"
test "$(flatpak info --user --show-ref "$app")" = "app/$app/$arch/stable"
grep -q 'saved setting' "$config/settings.txt"
printf 'Verified migration from a standalone bundle with settings preserved.\n'

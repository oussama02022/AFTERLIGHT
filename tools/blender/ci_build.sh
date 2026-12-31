#!/usr/bin/env bash
# Runs inside the read-only CI job. Free, pinned tools only. Never run yet.
set -euo pipefail
REPO=$PWD
export OUT=$REPO/out ASSETS=/tmp/assets
mkdir -p "$OUT/renders" /tmp/dl /tmp/blender "$ASSETS"
exec > >(tee "$OUT/renders/build.log") 2>&1

python3 -m py_compile tools/blender/*.py
sudo apt-get update -qq
sudo apt-get install -y -qq libxi6 libxxf86vm1 libxfixes3 libxrender1 libgl1 libsm6 libxkbcommon0 libegl1 unzip

cd /tmp/dl
base=https://download.blender.org/release/Blender4.5
file=blender-4.5.11-linux-x64.tar.xz
curl -fsSL -A "Mozilla/5.0" -O "$base/$file"
curl -fsSL -A "Mozilla/5.0" -O "$base/blender-4.5.11.sha256"
grep " $file$" blender-4.5.11.sha256 | sha256sum -c -
tar -xf "$file" -C /tmp/blender --strip-components=1
BL=/tmp/blender/blender

# MPFB 2.0.18, pinned commit
git init -q mpfb2
git -C mpfb2 fetch -q --depth 1 https://github.com/makehumancommunity/mpfb2 4096b0621eef0b73587d95feb759cf69cc7de756
git -C mpfb2 checkout -q FETCH_HEAD
$BL --command extension build --source-dir mpfb2/src/mpfb --output-filepath /tmp/mpfb.zip
$BL --command extension install-file -r user_default -e /tmp/mpfb.zip

# CC0 system assets (no published checksum known: hash is recorded)
zip=asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip
curl -fsSL -o assets.zip "https://files.makehumancommunity.org/$zip" || curl -fsSL -o assets.zip "https://files1.makehumancommunity.org/$zip"
sha256sum assets.zip | tee "$OUT/renders/assets.sha256.txt"
unzip -q assets.zip -d "$ASSETS"

cd "$REPO"
$BL --background --python-exit-code 1 --python tools/blender/build_head.py
$BL --background --python-exit-code 1 --python tools/blender/verify_head.py

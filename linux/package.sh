#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
name=nova-skin-studio-linux-x86_64
mkdir -p dist
tmp="$(mktemp -d dist/.assemble.XXXXXX)"
trap 'rm -rf -- "$tmp"' EXIT
dir="$tmp/$name"
mkdir -p "$dir"/{studio,licenses}
cp linux/studio/*.{py,qss,svg} "$dir/studio/"
cp build/linux/libnova_studio.so linux/main.py linux/nova-skin-studio.desktop \
   windows/icons/studio.svg nova-skin-studio install.sh README-Linux.md "$dir/"
cp LICENSE NOTICE "$dir/licenses/"
cp build/deps/LICENSE.txt "$dir/licenses/nova-ui-GPL-3.0.txt"
sed -n '2,/^\*\//p' build/deps/picosha2.h | sed '$d' >"$dir/licenses/PicoSHA2.txt"
cp build/deps/json-MIT.txt "$dir/licenses/nlohmann-json.txt"
"$dir/nova-skin-studio" --version
tar -C "$tmp" -czf "$tmp/$name.tar.gz" "$name"
if [[ -d "dist/$name" ]]; then mv "dist/$name" "$tmp/old"; fi
mv "$dir" "$tmp/$name.tar.gz" dist/
(cd dist && sha256sum "$name.tar.gz" > "$name.tar.gz.sha256")
echo "Linux 成品 $PWD/dist/$name/nova-skin-studio"

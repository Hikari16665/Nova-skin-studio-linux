#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Invoked by tests/linux/isolated.sh. Installs only under a newly created test prefix.
set -euo pipefail
root="$PWD"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
prefix="$tmp/本地 应用"
name=nova-skin-studio-linux-x86_64
(cd dist && sha256sum -c "$name.tar.gz.sha256")
tar xzf "dist/$name.tar.gz" -C "$tmp"
cd "$tmp/$name"
./install.sh --prefix "$prefix"
./install.sh --prefix "$prefix"
export PATH="$prefix/bin:$PATH"
[[ "$(command -v nova-skin-studio)" == "$prefix/bin/nova-skin-studio" ]]
nova-skin-studio --version
desktop-file-validate "$prefix/share/applications/nova-skin-studio.desktop"
cd "$root"
PYTHONPATH="$prefix/lib/nova-skin-studio" python3 tests/linux/exercise.py --cli "$prefix/bin/nova-skin-studio" "$@"
"$tmp/$name/install.sh" --prefix "$prefix" --uninstall
[[ ! -e "$prefix/lib/nova-skin-studio" && ! -L "$prefix/bin/nova-skin-studio" ]]
echo "PASS staged installation, upgrade and removal"

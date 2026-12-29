#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ "$(uname -sm)" == "Linux x86_64" ]] || { echo "需要 Linux x86_64" >&2; exit 1; }
python3 -c 'import PySide6.QtWidgets, PySide6.QtSvg'
python3 linux/fetch.py build/deps
cmake -S . -B build/linux -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON \
    -DSTUDIO_HEADER_DIR="$PWD/build/deps" -DNOVA_UI_DIR="$PWD/build/deps/nova-ui"
cmake --build build/linux --parallel "${JOBS:-4}"
ctest --test-dir build/linux --output-on-failure
./linux/package.sh

#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
set -euo pipefail
cd -- "$(dirname -- "$0")/../.."
sandbox="$(mktemp -d)"
trap 'rm -rf -- "$sandbox"' EXIT
mkdir -m 700 "$sandbox"/{home,run,tmp}
env -i PATH="$PATH" HOME="$sandbox/home" XDG_CONFIG_HOME="$sandbox/config" \
    XDG_DATA_HOME="$sandbox/data" XDG_STATE_HOME="$sandbox/state" XDG_CACHE_HOME="$sandbox/cache" \
    XDG_RUNTIME_DIR="$sandbox/run" TMPDIR="$sandbox/tmp" LANG=C.UTF-8 LC_ALL=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/linux" QT_QPA_PLATFORM=xcb QT_IM_MODULE=compose \
    QT_ACCESSIBILITY=0 NO_AT_BRIDGE=1 LIBGL_ALWAYS_SOFTWARE=1 \
    dbus-run-session --config-file="$PWD/tests/linux/session.conf" -- \
    xvfb-run -a -s "-screen 0 1600x1000x24 -nolisten tcp" "$@"

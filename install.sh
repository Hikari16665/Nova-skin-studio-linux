#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Local, opt-in per-user installation. No sudo or automatic file association.
set -euo pipefail
cd -- "$(dirname -- "$0")"
prefix="$HOME/.local"
remove=0
while (($#)); do
    case $1 in
        --prefix) prefix="${2:?请指定安装前缀}"; shift 2 ;;
        --uninstall) remove=1; shift ;;
        -h|--help) echo 'install.sh [--prefix DIR] [--uninstall]'; exit ;;
        *) echo "未知参数 $1" >&2; exit 2 ;;
    esac
done
prefix="$(realpath -m -- "$prefix")"
[[ "$prefix" != / && "$prefix" != *$'\n'* ]] || exit 2
app="$prefix/lib/nova-skin-studio"
cmd="$prefix/bin/nova-skin-studio"
desktop="$prefix/share/applications/nova-skin-studio.desktop"
icon="$prefix/share/icons/hicolor/scalable/apps/nova-skin-studio.svg"
marker="$app/.installed-by-studio"
if [[ -e "$app" || -L "$app" ]]; then
    [[ -f "$marker" && ! -L "$app" ]] || { echo "目标目录已被占用 $app" >&2; exit 1; }
fi
if [[ -e "$cmd" || -L "$cmd" ]]; then
    [[ -L "$cmd" && "$(readlink -- "$cmd")" == "$app/nova-skin-studio" ]] ||
        { echo "已有其他命令 $cmd" >&2; exit 1; }
fi
if ((remove)); then
    [[ -f "$marker" ]] || { echo "该位置没有工坊安装记录" >&2; exit 1; }
    rm -f -- "$cmd" "$desktop" "$icon"
    rm -rf -- "$app"
    echo "已移除工坊，作品和工程未改动。"
    exit
fi
if [[ ! -f "$marker" && ( -e "$desktop" || -e "$icon" ) ]]; then
    echo "已有同名应用入口或图标，未覆盖。" >&2; exit 1
fi
if [[ -f linux/main.py ]]; then
    src="$PWD/dist/nova-skin-studio-linux-x86_64"
    [[ -f "$src/main.py" ]] || { echo "请先运行 ./build-linux.sh" >&2; exit 1; }
else
    src="$PWD"
fi
"$src/nova-skin-studio" --version
mkdir -p -- "$(dirname "$app")" "$(dirname "$cmd")" "$(dirname "$desktop")" "$(dirname "$icon")"
stage="$(mktemp -d "$prefix/lib/.nova-skin-studio.XXXXXX")"
trap 'rm -rf -- "$stage"' EXIT
mkdir "$stage/app"
cp -R -- "$src"/{studio,licenses,main.py,libnova_studio.so,nova-skin-studio,studio.svg,README-Linux.md} "$stage/app/"
touch "$stage/app/.installed-by-studio"
if [[ -d "$app" ]]; then mv -- "$app" "$stage/old"; fi
if ! mv -- "$stage/app" "$app"; then
    if [[ -d "$stage/old" ]]; then mv -- "$stage/old" "$app"; fi
    exit 1
fi
ln -sfn -- "$app/nova-skin-studio" "$cmd"
install -m644 -- "$src/studio.svg" "$icon"
python3 - "$src/nova-skin-studio.desktop" "$desktop" "$cmd" <<'PY'
import sys
from pathlib import Path
src, dest, command = sys.argv[1:]
quoted = ''.join(('\\' if c in '"$' + chr(96) + '\\' else '') + c for c in command)
quoted = quoted.replace("\\", "\\\\").replace("%", "%%")
text = Path(src).read_text().replace("Exec=nova-skin-studio", f'Exec="{quoted}"')
Path(dest).write_text(text)
PY
echo "命令已就绪 $cmd"

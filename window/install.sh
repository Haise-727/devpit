#!/usr/bin/env bash
# Installs the devpit window: devpit in a window of its own. The command
# line does the work and needs none of this.
#
#   install.sh                 PySide6, then devpit in your apps menu
#   install.sh --no-packages   only the command and the menu entry
#   install.sh --remove        take the window off
#
# It runs in place, from the devpit folder.
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
BIN="$HOME/.local/bin"
VENV="$HOME/.local/share/devpit-window/venv"

pyside() {
    python3 -c 'import PySide6.QtQuick' 2>/dev/null || [ -x "$VENV/bin/python" ]
}

packages() {
    local sudo=""
    [ "$(id -u)" = 0 ] || sudo=sudo
    if command -v pacman >/dev/null; then
        $sudo pacman -S --needed pyside6 qt6-svg
    elif command -v apt-get >/dev/null; then
        if apt-cache show python3-pyside6.qtquick >/dev/null 2>&1; then
            $sudo apt-get install -y \
                python3-pyside6.{qtcore,qtgui,qtqml,qtquick,qtquickcontrols2,qtnetwork} \
                qml6-module-qtquick{,-controls,-effects,-layouts,-templates,-window} \
                qml6-module-qtqml-workerscript qt6-svg-plugins qt6-wayland
        else
            $sudo apt-get install -y python3-venv libgl1 libegl1 libxkbcommon0 libfontconfig1 libdbus-1-3
        fi
    elif command -v dnf >/dev/null; then
        $sudo dnf install -y python3-pyside6
    elif command -v zypper >/dev/null; then
        $sudo zypper install -y python3-pyside6
    fi
    pyside && return
    echo "no PySide6 package for this system, so it is put in $VENV"
    python3 -m venv "$VENV"
    "$VENV/bin/pip" install --upgrade PySide6-Essentials
}

case "${1:-}" in
    --remove)
        if [ -x "$HERE/devpit-window" ]; then "$HERE/devpit-window" --remove-menu-entry; fi
        rm -f "$BIN/devpit-window"
        rm -rf "$VENV"
        echo "the devpit window is removed"
        exit 0 ;;
    --no-packages) ;;
    "") pyside || packages ;;
    *) echo "usage: install.sh [--no-packages | --remove]" >&2; exit 2 ;;
esac

target="$HERE"
mkdir -p "$BIN"
ln -sfn "$target/devpit-window" "$BIN/devpit-window"
"$target/devpit-window" --menu-entry

pyside || echo "PySide6 is still missing, so the window cannot open yet."
echo "the devpit window is installed: open devpit from your apps"

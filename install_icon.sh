#!/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"

if [ -z "${PREFIX:-}" ]; then
    if [ "$(id -u)" -eq 0 ] || [ -w "/usr/local/share" ]; then
        PREFIX="/usr/local"
    else
        PREFIX="${HOME}/.local"
    fi
fi

ICON_SRC="${SCRIPT_DIR}/phoenix-browser.svg"
ICON_DST="${PREFIX}/share/icons/hicolor/scalable/apps/phoenix-browser.svg"

install -d "$(dirname "${ICON_DST}")"
install -m 644 "${ICON_SRC}" "${ICON_DST}"

echo "Icone installee : ${ICON_DST}"

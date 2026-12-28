#!/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"

if [ -z "${PREFIX:-}" ]; then
    if [ "$(id -u)" -eq 0 ] || [ -w "/usr/local/bin" ]; then
        PREFIX="/usr/local"
    else
        PREFIX="${HOME}/.local"
    fi
fi

if [ -x "${SCRIPT_DIR}/build/phx_browser" ]; then
    BIN_SRC="${SCRIPT_DIR}/build/phx_browser"
elif [ -x "build/phx_browser" ]; then
    BIN_SRC="build/phx_browser"
else
    echo "Binaire introuvable (${SCRIPT_DIR}/build/phx_browser). Lance d'abord ${SCRIPT_DIR}/build.sh"
    exit 1
fi

DESKTOP_SRC="${SCRIPT_DIR}/phx_browser.desktop"
ICON_SRC="${SCRIPT_DIR}/phoenix-browser.svg"
FETCHER_SRC="${SCRIPT_DIR}/web_fetcher.py"
PLAYER_SRC="${SCRIPT_DIR}/play_media.py"
BIN_DST="${PREFIX}/bin/phx_browser"
DESKTOP_DST="${PREFIX}/share/applications/phx_browser.desktop"
ICON_DST="${PREFIX}/share/icons/hicolor/scalable/apps/phoenix-browser.svg"
SHARE_DST="${PREFIX}/share/phx_browser"

install -d "${PREFIX}/bin" "${PREFIX}/share/applications" "${PREFIX}/share/icons/hicolor/scalable/apps" "${SHARE_DST}"
install -m 755 "${BIN_SRC}" "${BIN_DST}"
install -m 644 "${DESKTOP_SRC}" "${DESKTOP_DST}"
if [ -f "${ICON_SRC}" ]; then
    install -m 644 "${ICON_SRC}" "${ICON_DST}"
fi
if [ -f "${FETCHER_SRC}" ]; then
    install -m 755 "${FETCHER_SRC}" "${SHARE_DST}/web_fetcher.py"
fi
if [ -f "${PLAYER_SRC}" ]; then
    install -m 755 "${PLAYER_SRC}" "${SHARE_DST}/play_media.py"
    install -m 644 "${SCRIPT_DIR}/form_vault.py" "${SHARE_DST}/form_vault.py"
    install -m 644 "${SCRIPT_DIR}/download_handler.py" "${SHARE_DST}/download_handler.py"
    install -m 755 "${SCRIPT_DIR}/clip_helper.py" "${SHARE_DST}/clip_helper.py"
fi

echo "Installe : ${BIN_DST}"
echo "Module reseau : ${SHARE_DST}/web_fetcher.py"
echo "Entree bureau : ${DESKTOP_DST}"
if [ -f "${ICON_SRC}" ]; then
    echo "Icone : ${ICON_DST}"
fi

#!/bin/sh
set -eu

if [ -z "${PREFIX:-}" ]; then
    if [ "$(id -u)" -eq 0 ] || [ -w "/usr/local/bin" ]; then
        PREFIX="/usr/local"
    else
        PREFIX="${HOME}/.local"
    fi
fi

rm -f "${PREFIX}/bin/phx_browser"
rm -rf "${PREFIX}/share/phx_browser"
rm -f "${PREFIX}/share/applications/phx_browser.desktop"
rm -f "${PREFIX}/share/icons/hicolor/scalable/apps/phoenix-browser.svg"

echo "Phoenix Browser desinstalle de ${PREFIX}."

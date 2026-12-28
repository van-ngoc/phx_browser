#!/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
ROOT_DIR="$(dirname "${SCRIPT_DIR}")"
NAME="$(basename "${SCRIPT_DIR}")"
VERSION="1.0.0"
DIST_DIR="${ROOT_DIR}/dist"
ARCHIVE_TXZ="${DIST_DIR}/${NAME}-${VERSION}.tar.xz"
ARCHIVE_ZIP="${DIST_DIR}/${NAME}-${VERSION}.zip"
SUM_FILE="${DIST_DIR}/SHA256SUMS"

if [ ! -f "${ARCHIVE_TXZ}" ] || [ ! -f "${ARCHIVE_ZIP}" ]; then
    echo "Archives manquantes dans ${DIST_DIR}/. Lance d'abord ${SCRIPT_DIR}/package.sh"
    exit 1
fi

(
    cd "${DIST_DIR}"
    sha256sum "$(basename "${ARCHIVE_TXZ}")" "$(basename "${ARCHIVE_ZIP}")" > "${SUM_FILE}"
)
echo "Checksums generes dans ${SUM_FILE} :"
cat "${SUM_FILE}"

echo "Verification de l'integrite des archives..."
tar -tJf "${ARCHIVE_TXZ}" > /dev/null
unzip -tq "${ARCHIVE_ZIP}" > /dev/null
echo "OK : archives valides et integrees."

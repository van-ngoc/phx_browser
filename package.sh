#!/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
ROOT_DIR="$(dirname "${SCRIPT_DIR}")"
NAME="$(basename "${SCRIPT_DIR}")"
VERSION="1.0.0"
DIST_DIR="${ROOT_DIR}/dist"

mkdir -p "${DIST_DIR}"

echo "Creation des archives de distribution..."
(
    cd "${ROOT_DIR}"
    tar -cJf "${DIST_DIR}/${NAME}-${VERSION}.tar.xz" "${NAME}/"
    zip -rq "${DIST_DIR}/${NAME}-${VERSION}.zip" "${NAME}/"
)

echo "Archives generees dans ${DIST_DIR}/ :"
ls -lh "${DIST_DIR}/${NAME}-${VERSION}."*

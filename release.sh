#!/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
ROOT_DIR="$(dirname "${SCRIPT_DIR}")"

echo "[1/4] Nettoyage..."
rm -rf "${SCRIPT_DIR}/build" "${ROOT_DIR}/build" "${ROOT_DIR}/dist"

echo "[2/4] Compilation et tests..."
"${SCRIPT_DIR}/build.sh"

echo "[3/4] Creation des archives..."
"${SCRIPT_DIR}/package.sh"

echo "[4/4] Verification des checksums et de l'integrite..."
"${SCRIPT_DIR}/verify_release.sh"

echo "Release 1.0.0 prete dans ${ROOT_DIR}/dist/."

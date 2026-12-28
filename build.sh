#!/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
BUILD_DIR="${SCRIPT_DIR}/build"
OUT_BIN="${BUILD_DIR}/phx_browser"
TEST_BIN="${BUILD_DIR}/phx_browser_tests"

mkdir -p "${BUILD_DIR}"

echo "[1/3] Compilation des tests unitaires..."
phxc "${SCRIPT_DIR}/test_suite.phx" -o "${TEST_BIN}"

echo "[2/3] Execution de la suite de tests..."
"${TEST_BIN}"

echo "[3/3] Compilation du binaire principal..."
phxc "${SCRIPT_DIR}/main.phx" -o "${OUT_BIN}"

if [ "${PWD}" != "${SCRIPT_DIR}" ]; then
    mkdir -p build
    cp -f "${TEST_BIN}" "build/phx_browser_tests"
    cp -f "${OUT_BIN}" "build/phx_browser"
fi

echo "OK : ${OUT_BIN} compile et valide."

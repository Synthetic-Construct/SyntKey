#!/usr/bin/env bash
# Source this file: source scripts/activate-idf.sh
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    echo "Use: source scripts/activate-idf.sh" >&2
    exit 1
fi
syntkey_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export IDF_TOOLS_PATH="${IDF_TOOLS_PATH:-$syntkey_root/.tools/espressif}"
if [[ ! -f "$syntkey_root/.tools/esp-idf/export.sh" ]]; then
    echo "Run first: bash scripts/setup-idf.sh" >&2
    return 1
fi
source "$syntkey_root/.tools/esp-idf/export.sh"

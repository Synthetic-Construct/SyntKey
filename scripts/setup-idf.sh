#!/usr/bin/env bash
set -euo pipefail
syntkey_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
syntkey_sdk="$syntkey_root/.tools/esp-idf"
mkdir -p "$syntkey_root/.tools"
if [[ ! -d "$syntkey_sdk" ]]; then
    git clone --branch v5.5 --depth 1 --recurse-submodules --shallow-submodules \
        https://github.com/espressif/esp-idf.git "$syntkey_sdk"
fi
export IDF_TOOLS_PATH="${IDF_TOOLS_PATH:-$syntkey_root/.tools/espressif}"
bash "$syntkey_sdk/install.sh" esp32s3

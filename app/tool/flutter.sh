#!/usr/bin/env bash
set -euo pipefail
syntkey_app="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PUB_CACHE="$syntkey_app/.tools/pub-cache"
export GRADLE_USER_HOME="$syntkey_app/.tools/gradle"
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Android/Sdk}"
export CI=true
if [[ ! -x "$syntkey_app/.tools/flutter/bin/flutter" ]]; then
    echo "Local Flutter SDK not found. See app/README.md" >&2
    exit 1
fi
cd "$syntkey_app"
exec "$syntkey_app/.tools/flutter/bin/flutter" --suppress-analytics "$@"

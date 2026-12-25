#!/usr/bin/env bash
set -euo pipefail
syntkey_mcp_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export UV_CACHE_DIR="$syntkey_mcp_root/.cache/uv"
if command -v uv >/dev/null 2>&1; then
  uv venv --python 3.14 "$syntkey_mcp_root/.venv"
  uv pip sync --python "$syntkey_mcp_root/.venv/bin/python" "$syntkey_mcp_root/requirements.lock"
else
  python3 -m venv "$syntkey_mcp_root/.venv"
  "$syntkey_mcp_root/.venv/bin/python" -m pip install -r "$syntkey_mcp_root/requirements.lock"
fi
if [[ "${1:-}" == "--tunnel" ]]; then
  [[ "$(uname -s)" == Linux && "$(uname -m)" == x86_64 ]] || {
    echo 'The bundled tunnel installer supports Linux x86_64 only.' >&2
    exit 1
  }
  mkdir -p "$syntkey_mcp_root/.tools"
  curl -fL 'https://github.com/cloudflare/cloudflared/releases/download/2026.12.0/cloudflared-linux-amd64' \
    -o "$syntkey_mcp_root/.tools/cloudflared.download"
  printf '%s  %s\n' '55a73f40dfac9bee4a3bde83d8e8ff9364ba35816c4921adca949dc4fb9ba3ef' \
    "$syntkey_mcp_root/.tools/cloudflared.download" | sha256sum --check -
  mv "$syntkey_mcp_root/.tools/cloudflared.download" "$syntkey_mcp_root/.tools/cloudflared"
  chmod 755 "$syntkey_mcp_root/.tools/cloudflared"
fi
echo 'SyntKey MCP dependencies are ready.'

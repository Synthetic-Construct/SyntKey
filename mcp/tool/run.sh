#!/usr/bin/env bash
set -euo pipefail
syntkey_mcp_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPATH="$syntkey_mcp_root/src"
exec "$syntkey_mcp_root/.venv/bin/python" -m syntkey_mcp.server "$@"

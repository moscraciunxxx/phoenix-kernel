#!/usr/bin/env bash
# Launch Phoenix locally on 127.0.0.1:8787 (MemoryStore unless .env sets PHOENIX_DATABASE_URL).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ ! -x "$ROOT/.venv/bin/phoenix" && ! -x "$ROOT/.venv/bin/python" ]]; then
  echo "missing phoenix/.venv — create it:" >&2
  echo "  python3 -m venv .venv && .venv/bin/python -m pip install -U pip && .venv/bin/pip install -e '.[dev]'" >&2
  exit 1
fi

# shellcheck disable=SC1091
source "$ROOT/.venv/bin/activate"
export PHOENIX_SEED="${PHOENIX_SEED:-42}"

echo "phoenix cwd=$ROOT seed=$PHOENIX_SEED bind=127.0.0.1:8787"
exec phoenix

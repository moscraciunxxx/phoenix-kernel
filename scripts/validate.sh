#!/usr/bin/env bash
# Phoenix validation: pytest + optional local API smoke. Never kills a sibling demo.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PY="${ROOT}/.venv/bin/python"

if [[ ! -x "$PY" ]]; then
  echo "missing interpreter: $PY" >&2
  exit 2
fi

echo "== pytest =="
"$PY" -m pytest -q --tb=short
echo

PORT_BUSY=0
if command -v nc >/dev/null 2>&1 && nc -z 127.0.0.1 8787 >/dev/null 2>&1; then
  PORT_BUSY=1
fi

smoke() {
  echo "== API smoke against $1 =="
  curl -fsS -m 5 "$1/health"
  echo
  curl -fsS -m 8 "$1/api/snapshot" | "$PY" -c 'import json,sys; d=json.load(sys.stdin); print("snapshot mode=", d.get("mode"), "works=", len(d.get("works") or []), "phase=", d.get("phase"))'
}

if [[ "$PORT_BUSY" -eq 1 ]]; then
  echo "127.0.0.1:8787 already listening (sibling/demo). Curl only; not stopping it."
  smoke "http://127.0.0.1:8787"
  exit 0
fi

echo "== starting ephemeral API on 127.0.0.1:8787 =="
"$PY" -m phoenix.api >/tmp/phoenix-validate-api.log 2>&1 &
pid=$!
cleanup() {
  if kill -0 "$pid" >/dev/null 2>&1; then
    kill "$pid" >/dev/null 2>&1 || true
    wait "$pid" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

for _ in $(seq 1 40); do
  if curl -fsS -m 1 http://127.0.0.1:8787/health >/dev/null 2>&1; then
    break
  fi
  sleep 0.1
done
smoke "http://127.0.0.1:8787"

#!/usr/bin/env python3
"""Print Phoenix env readiness: store mode, python, pytest, schema files."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_env() -> None:
    path = ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


def main() -> int:
    load_env()
    src = ROOT / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))

    print(f"python: {sys.version.split()[0]}")
    print(f"python_executable: {sys.executable}")

    dsn = os.environ.get("PHOENIX_DATABASE_URL", "").strip()
    if dsn:
        store_mode = "crdb"
        store_note = "PHOENIX_DATABASE_URL is set (value not printed) → CrdbStore"
    else:
        store_mode = "memory"
        store_note = "PHOENIX_DATABASE_URL omitted/empty → MemoryStore"

    try:
        if dsn:
            from phoenix.crdb_store import CrdbStore  # noqa: F401

            store_note += "; phoenix.crdb_store.CrdbStore importable"
        else:
            from phoenix.memory_store import MemoryStore  # noqa: F401

            store_note += "; phoenix.memory_store.MemoryStore importable"
    except Exception as exc:
        store_note += f"; store import failed: {type(exc).__name__}: {exc}"

    print(f"store_mode: {store_mode}")
    print(f"store_note: {store_note}")

    try:
        import pytest

        print(f"pytest: import ok ({pytest.__version__})")
        pytest_ok = True
    except Exception as exc:
        print(f"pytest: IMPORT FAIL ({type(exc).__name__}: {exc})")
        pytest_ok = False

    try:
        import phoenix
        from phoenix.api import main as _phoenix_main  # noqa: F401

        print(f"phoenix_cli: importable (phoenix.api:main)")
        print(f"phoenix_package: {phoenix.__file__}")
        cli_ok = True
    except Exception as exc:
        print(f"phoenix_cli: IMPORT FAIL ({type(exc).__name__}: {exc})")
        cli_ok = False

    schema_ok = True
    for name in ("001_init.sql", "002_seed.sql"):
        path = ROOT / "schema" / name
        exists = path.is_file()
        schema_ok = schema_ok and exists
        print(f"schema_{name}: {'exists' if exists else 'MISSING'} ({path})")

    apply_schema = ROOT / "scripts" / "apply_schema.py"
    print(f"apply_schema.py: {'exists' if apply_schema.is_file() else 'MISSING'} ({apply_schema})")

    seed = os.environ.get("PHOENIX_SEED", "")
    print(f"PHOENIX_SEED: {seed or '(unset, code default 42)'}")
    print(f"PHOENIX_CLUSTER_ID: {'set' if os.environ.get('PHOENIX_CLUSTER_ID', '').strip() else 'unset'}")
    print(f"PHOENIX_MCP_TOKEN: {'set' if os.environ.get('PHOENIX_MCP_TOKEN', '').strip() else 'unset'}")
    print(f"PHOENIX_CCLOUD_BIN: {os.environ.get('PHOENIX_CCLOUD_BIN') or '(unset, default ccloud)'}")

    ok = pytest_ok and cli_ok and schema_ok
    print(f"ready: {'yes' if ok else 'no'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

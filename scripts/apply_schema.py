#!/usr/bin/env python3
"""Apply schema/001_init.sql + 002_seed.sql + 003_live_owners.sql to PHOENIX_DATABASE_URL."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]


def load_env() -> None:
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


def statements(path: Path) -> list[str]:
    text = path.read_text()
    chunks: list[str] = []
    buf: list[str] = []
    for raw in text.splitlines():
        line = raw.split("--", 1)[0].rstrip()
        if not line:
            continue
        buf.append(line)
        if line.endswith(";"):
            chunks.append("\n".join(buf))
            buf = []
    if buf:
        chunks.append("\n".join(buf))
    return chunks


def main() -> int:
    load_env()
    dsn = os.environ.get("PHOENIX_DATABASE_URL", "").strip()
    if not dsn:
        print("PHOENIX_DATABASE_URL is empty. Paste the Cloud Console connection string into .env", file=sys.stderr)
        return 2
    files = [
        ROOT / "schema" / "001_init.sql",
        ROOT / "schema" / "002_seed.sql",
        ROOT / "schema" / "003_live_owners.sql",
    ]
    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT version()")
            print("connected:", cur.fetchone()[0][:80])
            for path in files:
                print("applying", path.name)
                for stmt in statements(path):
                    try:
                        cur.execute(stmt)
                    except Exception as exc:
                        msg = str(exc)
                        if "feature.vector_index.enabled" in stmt or "already exists" in msg.lower():
                            print("  skip:", msg.splitlines()[0][:160])
                            continue
                        raise
    print("schema ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Static Phoenix schema tests. No live CockroachDB required."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INIT = ROOT / "schema" / "001_init.sql"
SEED = ROOT / "schema" / "002_seed.sql"

_CREATE_TABLE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)\s*\(",
    re.IGNORECASE,
)


def _create_table_ddl(sql: str, name: str) -> str:
    """Return the CREATE TABLE ... ( ... ) statement for ``name``."""
    for match in _CREATE_TABLE_RE.finditer(sql):
        if match.group(1).lower() != name.lower():
            continue
        start = match.start()
        paren = match.end() - 1
        depth = 0
        for idx, char in enumerate(sql[paren:], start=paren):
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0:
                    return sql[start : idx + 1]
        return sql[start:]
    return ""


def _table_names(sql: str) -> set[str]:
    return {match.group(1).lower() for match in _CREATE_TABLE_RE.finditer(sql)}


def test_sql_files_exist() -> None:
    assert INIT.is_file(), f"missing {INIT}"
    assert SEED.is_file(), f"missing {SEED}"
    assert INIT.read_text(encoding="utf-8").strip()
    assert SEED.read_text(encoding="utf-8").strip()


def test_init_sql_contains_vector_index_and_invariants() -> None:
    sql = INIT.read_text(encoding="utf-8")
    assert "VECTOR INDEX" in sql
    assert "vector_cosine_ops" in sql

    comments = "\n".join(
        line for line in sql.splitlines() if line.lstrip().startswith("--")
    )
    assert "23505" in comments
    assert re.search(r"unique\s+race|race.*23505|23505.*unique", comments, re.I)
    assert "AS OF" in comments


def test_no_vector_index_on_works() -> None:
    sql = INIT.read_text(encoding="utf-8")
    works = _create_table_ddl(sql, "works")
    assert works, "CREATE TABLE works is required"
    assert re.search(r"VECTOR\s+INDEX", works, re.I) is None
    assert re.search(r"\bVECTOR\s*\(", works, re.I) is None
    assert re.search(r"CREATE\s+VECTOR\s+INDEX\b.*\bworks\b", sql, re.I) is None


def test_playbooks_and_episodes_are_separate_tables() -> None:
    sql = INIT.read_text(encoding="utf-8")
    tables = _table_names(sql)
    assert "playbooks" in tables
    assert "episodes" in tables
    playbooks = _create_table_ddl(sql, "playbooks")
    episodes = _create_table_ddl(sql, "episodes")
    assert playbooks and episodes
    assert playbooks != episodes
    assert re.search(r"VECTOR\s+INDEX", playbooks, re.I)
    assert re.search(r"VECTOR\s+INDEX", episodes, re.I)


def test_required_kernel_tables_exist() -> None:
    sql = INIT.read_text(encoding="utf-8")
    tables = _table_names(sql)
    assert tables >= {
        "tenants",
        "works",
        "steps",
        "acts",
        "playbooks",
        "episodes",
        "outbox",
        "live_owners",
    }


def test_seed_has_acme_refund_playbooks_and_384d_vectors() -> None:
    sql = SEED.read_text(encoding="utf-8")
    assert "t_acme" in sql
    assert sql.lower().count("'refund'") >= 4
    vectors = re.findall(r"'\[([0-9eE+.\-, ]+)\]'", sql)
    assert len(vectors) >= 4
    for raw in vectors[:4]:
        dims = [part for part in raw.split(",") if part.strip()]
        assert len(dims) == 384

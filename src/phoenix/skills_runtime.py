"""Runtime Agent Skills loader. Skills count only when the Auditor invokes them."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from phoenix.mcp_client import READ_TOOLS, WRITE_TOOLS

SKILLS_DIR = Path(__file__).resolve().parent / "skills"

# Catalog on disk does not count. Only Auditor.invoke_skill appends here.
_COUNTED: list[str] = []

# C-SPANN: tenant_id / kind are equality prefixes; ANN is ORDER BY embedding <=> $1.
PLAYBOOK_ANN_SQL = (
    "SELECT tenant_id, kind FROM playbooks "
    "WHERE tenant_id = 't_acme' AND kind = 'refund' "
    "ORDER BY embedding <=> $1 "
    "LIMIT 3"
)

TRIAGE_NAME = "triaging-live-sql-activity"

_BUNDLED_TRIAGE = """---
name: triaging-live-sql-activity
description: EXPLAIN a live playbook ANN query and inspect running queries via Managed MCP.
---

# Triaging live SQL activity (Phoenix local copy)

Runtime skill — not `npx skills add`. Auditor invokes this over Managed MCP (read-only).

## Tools

- `show_running_queries` — currently executing statements
- `explain_query` — EXPLAIN a SELECT (not EXPLAIN ANALYZE)

## Canned Phoenix inspection

Prefix-equality C-SPANN lookup on playbooks, then cosine ANN:

```sql
SELECT tenant_id, kind
FROM playbooks
WHERE tenant_id = 't_acme' AND kind = 'refund'
ORDER BY embedding <=> $1
LIMIT 3
```

Do not write. Do not cancel queries in the demo.
"""


def _norm(name: str) -> str:
    return name.strip().lower().replace("_", "-")


def _file_stem(skill_name: str) -> str:
    return _norm(skill_name).replace("-", "_")


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    meta: dict[str, str] = {}
    body = text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            raw_meta, body = parts[1], parts[2].lstrip("\n")
            for line in raw_meta.splitlines():
                if ":" in line:
                    key, val = line.split(":", 1)
                    meta[key.strip()] = val.strip()
    return meta, body


def _skill_dict(text: str, path: Path | None = None) -> dict[str, Any]:
    meta, body = _parse_frontmatter(text)
    name = _norm(meta.get("name") or (path.stem if path else TRIAGE_NAME))
    return {
        "name": name,
        "description": meta.get("description", ""),
        "body": body,
        "path": str(path) if path else None,
        "frontmatter": meta,
    }


def list_skills() -> list[str]:
    """Bundled catalog. Listing a file is not a runtime skill use."""
    names = {TRIAGE_NAME}
    if SKILLS_DIR.is_dir():
        for path in SKILLS_DIR.glob("*.md"):
            names.add(_norm(path.stem))
    return sorted(names)


def counted() -> list[str]:
    """Skills that count: only those Auditor.invoke_skill ran this process."""
    return list(_COUNTED)


def reset_invocations() -> None:
    _COUNTED.clear()


def mark_invoked(name: str) -> str:
    key = _norm(name)
    if key not in _COUNTED:
        _COUNTED.append(key)
    return key


def load(name: str) -> dict[str, Any]:
    """Load skill text. Does not count; npx install / catalog load is not runtime."""
    key = _norm(name)
    path = SKILLS_DIR / f"{_file_stem(key)}.md"
    if path.is_file():
        return _skill_dict(path.read_text(encoding="utf-8"), path)
    if key == TRIAGE_NAME:
        return _skill_dict(_BUNDLED_TRIAGE, None)
    raise KeyError(name)


def load_skill(name: str) -> dict[str, Any]:
    """Alias for API fallback import. Still does not count as a skill use."""
    return load(name)


def _assert_read_only(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for step in steps:
        tool = str(step.get("name") or "")
        if tool in WRITE_TOOLS or tool not in READ_TOOLS:
            raise ValueError(f"refusing non-read MCP tool {tool!r}")
    return steps


def plan(name: str) -> list[dict[str, Any]]:
    """Return MCP tool calls for a skill. Read-only Cloud MCP tools only."""
    key = _norm(name)
    if key == TRIAGE_NAME:
        return _assert_read_only(
            [
                {"name": "show_running_queries", "arguments": {}},
                {"name": "get_table_schema", "arguments": {"table": "playbooks"}},
                {"name": "explain_query", "arguments": {"sql": PLAYBOOK_ANN_SQL}},
            ]
        )
    if key == "cockroachdb-sql":
        return _assert_read_only(
            [{"name": "explain_query", "arguments": {"sql": PLAYBOOK_ANN_SQL}}]
        )
    raise KeyError(name)

# TOOLS agent report

Owner files only. Kernel / store / schema / web / api were not modified.

## Files written

| Path | Role |
|---|---|
| `src/phoenix/mcp_client.py` | HTTP JSON-RPC 2.0 client for Managed MCP |
| `src/phoenix/ccloud_cli.py` | Honest `ccloud` subprocess wrapper |
| `src/phoenix/skills_runtime.py` | Runtime skill loader + MCP plan |
| `src/phoenix/auditor.py` | Facade: skill + MCP EXPLAIN + backup list |
| `src/phoenix/skills/triaging_live_sql_activity.md` | Bundled local copy of skill metadata |
| `tests/test_tools.py` | httpx/subprocess mocks, stub, verb refusal |
| `docs/agent_reports/tools.md` | This report |

## Facts honored

- MCP URL is `https://cockroachlabs.cloud/mcp` (JSON-RPC 2.0 POST).
- Auth: `Authorization: Bearer {token}` and `mcp-cluster-id: {cluster uuid}`.
- Default read-only. Callable tools: `get_table_schema`, `explain_query`, `show_running_queries`, `list_tables`.
- Write tools (`create_database`, `create_table`, `insert_rows`) are refused in `McpClient.call_tool`.
- `ccloud` verbs used: `cluster backup list`, `cluster info` (and `cluster create` only inside `forbidden_create_demo()`).
- `ccloud cluster backup create` does **not** exist. The only source occurrence is a comment that says so. `run()` refuses backup/restore create token pairs without spawning.
- `ccloud cluster restore create` exists but is never invoked (demo).
- Weak-SA `ccloud cluster create` is attempted only in `forbidden_create_demo()`, which captures exit/stderr. Missing binary → `{ok: False, sqlstate_like: "403", error: "ccloud not installed or forbidden"}`.
- `Auditor.invoke_skill("triaging-live-sql-activity")` maps to `mcp.explain_query` on the canned playbook ANN SELECT (`tenant_id` / `kind` equality, `ORDER BY embedding <=> $1`).
- If `PHOENIX_MCP_TOKEN` is unset, `Auditor.explain()` / `snapshot_explain()` return `{ok, stub: true, skill, tool, sql, note}` so the UI works offline.

## API for API_UI

```python
from phoenix.auditor import Auditor

auditor = Auditor()                    # optional mcp=, ccloud=
auditor.explain()                      # alias of snapshot_explain()
auditor.snapshot_explain()             # skill + MCP or stub
auditor.invoke_skill("triaging-live-sql-activity")
auditor.backup_posture()               # latest managed backup id via list
auditor.last_explain                   # last explain/stub payload
```

Env: `PHOENIX_MCP_TOKEN`, `PHOENIX_CLUSTER_ID`, `PHOENIX_CCLOUD_BIN`, `PHOENIX_CLUSTER_NAME`.

## Pytest

```
cd phoenix && uv sync --extra dev && .venv/bin/python -m pytest tests/test_tools.py -q
..............                                                           [100%]
14 passed in 0.30s
```

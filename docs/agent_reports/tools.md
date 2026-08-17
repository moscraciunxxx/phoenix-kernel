# TOOLS agent report

Owner files only. Kernel / store / schema / web / api were not modified.

## Files written

| Path | Role |
|---|---|
| `src/phoenix/mcp_client.py` | HTTP JSON-RPC 2.0 client; write tools refused before HTTP |
| `src/phoenix/ccloud_cli.py` | Honest `ccloud` wrapper + `backup_list` / `cluster_info` helpers |
| `src/phoenix/skills_runtime.py` | Runtime skill loader; catalog load does not count |
| `src/phoenix/auditor.py` | Single facade: `explain` / `snapshot_explain` / `invoke_skill` |
| `src/phoenix/skills/triaging_live_sql_activity.md` | Bundled local copy of skill metadata |
| `tests/test_tools.py` | httpx/subprocess mocks, write refuse, 23505≠40001, runtime count |
| `docs/agent_reports/tools.md` | This report |

## Honesty (this pass)

| Rule | Status |
|---|---|
| MCP URL `https://cockroachlabs.cloud/mcp` JSON-RPC 2.0 | pass |
| Auth: Bearer + `mcp-cluster-id` | pass |
| Read tools only: `explain_query`, `get_table_schema`, `show_running_queries`, `list_tables` | pass |
| Write tools (`create_database`, `create_table`, `insert_rows`) refused, including `rpc("tools/call")` before POST | pass |
| `ccloud cluster backup list` / `cluster info` allowed | pass |
| `ccloud cluster backup create` never spawned; only a comment saying the verb does not exist | pass |
| Weak-SA `cluster create` demo always `ok: false` / 403-like — never fake success | pass |
| Unique race is SQLSTATE **23505**, never labeled **40001** | pass |
| Skills count only when `Auditor.invoke_skill` / `explain` / `snapshot_explain` runs | pass |
| `PHOENIX_MCP_TOKEN` unset → `Auditor.explain()` `stub=true` | pass |

Official ccloud backup verbs are `cluster backup list` and `cluster backup config get/update`. Restore is `cluster restore create` (exists, refused in demo). There is no on-demand `cluster backup create`. Official Cloud MCP write tools are `create_database` / `create_table` / `insert_rows`.

## API for API_UI

```python
from phoenix.auditor import Auditor, classify_sqlstate, explain

auditor = Auditor()                    # optional mcp=, ccloud=
auditor.explain()                      # alias of snapshot_explain()
auditor.snapshot_explain()             # skill + MCP or stub
auditor.invoke_skill("triaging-live-sql-activity")
auditor.backup_posture()               # latest managed backup id via list
auditor.classify_sqlstate("23505")     # unique_violation, not 40001
auditor.last_explain                   # last explain/stub payload
```

`triaging-live-sql-activity` maps to `explain_query` on the canned playbook ANN SELECT (`tenant_id` / `kind` equality, `ORDER BY embedding <=> $1`), plus read-only `show_running_queries` / `get_table_schema`.

Env: `PHOENIX_MCP_TOKEN`, `PHOENIX_CLUSTER_ID`, `PHOENIX_CCLOUD_BIN`, `PHOENIX_CLUSTER_NAME`.

Compatibility aliases for API fallback imports: `phoenix.ccloud_cli.backup_list`, `phoenix.ccloud_cli.cluster_info`, `phoenix.skills_runtime.load_skill`, `phoenix.auditor.explain`.

## Pytest

```
cd phoenix && .venv/bin/python -m pytest tests/test_tools.py -q
....................                                                     [100%]
20 passed in 0.64s
```

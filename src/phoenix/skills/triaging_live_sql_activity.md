---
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

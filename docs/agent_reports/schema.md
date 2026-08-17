# SCHEMA agent report

Static CockroachDB 26.x schema for Phoenix. No `src/` or `web/` edits.

## Files

| Path | Role |
|---|---|
| `schema/001_init.sql` | Cluster setting, 7 tables, lease index, live-owner unique, C-SPANN VECTOR INDEX on playbooks + episodes only, role grant comments |
| `schema/002_seed.sql` | Tenant `t_acme`, 4 `kind='refund'` playbooks, 384-d patterned VECTOR literals (not random). Fake checkout ids `chk_acme_1001`–`1004`. No PHI |
| `tests/test_schema.py` | Parse-only pytest (no live CRDB) |

## Tests

```
cd phoenix && uv run --with pytest pytest tests/test_schema.py -v
```

Result: **6 passed** (pytest 9.1.1). Also works as `python3 -m pytest tests/test_schema.py -v` if pytest is on `PYTHONPATH`.

## CRDB syntax — unsure (not executed against a live 26.x cluster)

1. **`VECTOR INDEX (tenant_id, kind, embedding vector_cosine_ops)`** — official v26.2 docs show prefix columns and `vector_cosine_ops` in separate examples. Combined form (prefix + opclass on the VECTOR column) is the intended pgvector-compatible reading; not verified live.
2. **`CREATE UNIQUE INDEX works_one_live_owner ON works (id) WHERE owner_id IS NOT NULL`** — may be rejected as redundant with the PK, or accepted but never emit **23505** on `UPDATE` of the same row. Fallback noted in SQL: `UNIQUE (id, owner_id) WHERE owner_id IS NOT NULL`. Kernel claim should still treat unique races as 23505, not 40001.
3. **`SET CLUSTER SETTING feature.vector_index.enabled = true`** — Cloud Basic often requires enabling this in the console; SQL may 403/reject for non-admin users and abort the rest of the script.
4. **`CREATE TABLE IF NOT EXISTS` + inline `VECTOR INDEX`** — documented for `CREATE TABLE`; `IF NOT EXISTS` combination not re-checked on 26.x.
5. **Role GRANTs** — left as comments (`worker` / `reaper` / `auditor`, auditor SELECT only) so a Cloud SQL user without `CREATEROLE` can still apply the schema.
6. **`steps` has `UNIQUE (work_id, step_no)` but no explicit PRIMARY KEY** — CRDB will synthesize a hidden `rowid` PK.

## Invariants encoded

- C-SPANN prefixes: equality / IN only.
- No vector index on `works` or open leases.
- Playbooks and episodes are separate tables, each with its own VECTOR INDEX.
- Resurrection comment: `AS OF SYSTEM TIME last_commit_ts`.
- Outbox idempotency: `UNIQUE (work_id, step_no, epoch)`.

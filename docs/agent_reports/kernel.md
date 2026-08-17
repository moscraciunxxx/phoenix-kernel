# Agent report — KERNEL

**Agent:** KERNEL  
**Root:** `/Volumes/Seagate/Coding Compete/projects/cockroachdb-ai-hackathon/phoenix/`  
**Scope (CONTRACT):** `src/phoenix/{models,embed,store,memory_store,kernel,outbox}.py`, `tests/test_kernel.py`, `tests/test_outbox.py`, `tests/conftest.py`. Must not touch `web/`, `schema/`, `api.py`.

## Sources read

- `docs/SPEC.md` — invariants (23505, epoch, AS OF, equality prefix)
- `docs/CONTRACT.md` — Store protocol, ClaimResult, TENANT_DEMO, env
- `docs/ARCHITECTURE.md` — Worker/Reaper paths, tables, outbox
- `schema/001_init.sql` — owner_id, step.kind, act hash chain, outbox UNIQUE (work_id, step_no, epoch)
- `schema/002_seed.sql` — three t_acme refund playbook titles/ids

## Files written

| Path | Purpose |
|---|---|
| `src/phoenix/models.py` | Work, Step, Act, PlaybookHit, EpisodeHit, OutboxItem, ClaimResult; `TENANT_DEMO='t_acme'` |
| `src/phoenix/embed.py` | `embed(text) -> list[float]` 384-d, SHA-256 chunks, [-1,1], L2; `PHOENIX_SEED` (default 42) |
| `src/phoenix/store.py` | `Store` Protocol matching CONTRACT.md exactly |
| `src/phoenix/memory_store.py` | Thread-safe Store: 23505, steal/claim epoch++, AS OF via `committed_at`, cosine retrieve, 3 refund playbooks |
| `src/phoenix/kernel.py` | `WorkerCycle`: create_work (validate/refund/notify), tick (one step), kill, double_claim |
| `src/phoenix/outbox.py` | Drain marks sent; same id never delivered twice |
| `tests/conftest.py` | `PHOENIX_SEED=42`, store/kernel fixtures |
| `tests/test_kernel.py` | 23505, kill→next step, stale epoch, prefix retrieve, embed |
| `tests/test_outbox.py` | Outbox idempotent drain |
| `docs/agent_reports/kernel.md` | This report |

## Invariants

- Live-owner race loser: `sqlstate='23505'`, never 40001
- Epoch increments on steal/claim; `reject_stale_act` if `epoch < work.epoch`
- Resurrection: `as_of_steps` (`committed_at <= last_commit_ts`); successor continues next `step_no`
- Vector retrieve: `tenant_id ==` and `kind ==` only, then cosine top-k
- Refund side-effect: outbox `dest='ledger'`; enqueue id is deterministic per `(work_id, step_no)`

## Tests

```
.venv python3 -m pytest tests/ -q
26 passed in 0.04s
```

Kernel/outbox subset: **6 passed** (`test_kernel.py` + `test_outbox.py`).

## Notes for orchestrator / API_UI

- `Work.owner_id` is the SQL column; `.owner` is an alias
- Extra MemoryStore helpers (not on Protocol): `create_work`, `get_work`, `list_works`, `get_steps`, `list_acts`, `list_outbox`, `kill`, `complete_step`, `set_state`, `snapshot`, `add_episode`
- `WorkerCycle.tick` returns `TickResult` (work, claim, step, playbooks, episodes, resurrected)
- `WorkerCycle.double_claim` → `(ClaimResult, ClaimResult)` for `POST /api/double-claim`
- `MemoryStore.snapshot()` is the local `GET /api/snapshot` payload (works/steps/acts/outbox)

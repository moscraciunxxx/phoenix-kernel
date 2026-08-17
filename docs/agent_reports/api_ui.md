# Agent report — API_UI

**Agent:** API_UI  
**Root:** `/Volumes/Seagate/Coding Compete/projects/cockroachdb-ai-hackathon/phoenix/`  
**Scope (CONTRACT):** `src/phoenix/api.py`, `src/phoenix/worker.py`, `src/phoenix/reaper.py`, `web/**`, `tests/test_api.py` (+ this report). Did not rewrite kernel / schema.

## Sources read

- `docs/SPEC.md`, `docs/CONTRACT.md`, `docs/ARCHITECTURE.md`, `docs/STORYBOARD.md`
- `schema/001_init.sql` (works.owner_id, lease_expires_at, AS OF last_commit_ts, 23505 unique owner)
- Kernel once it landed: `memory_store.py`, `kernel.py` (`WorkerCycle`, `TickResult`), `models.py`, `auditor.py`

## Files written

| Path | Purpose |
|---|---|
| `src/phoenix/api.py` | FastAPI: health, snapshot, work, tick, kill, double-claim, explain; static `web/`; `main()` → 127.0.0.1:8787 |
| `src/phoenix/worker.py` | `DemoRuntime` + `WorkerCycle`; prefers kernel `MemoryStore` / `WorkerCycle`; `FallbackMemoryStore` if imports fail |
| `src/phoenix/reaper.py` | `steal_expired(store, worker_id, now, lease_s)` wrapper |
| `web/index.html` | Cinematic HUD: title, chips, process table, actions, retrieve, AS OF, explain, log. No chat. |
| `web/app.js` | Poll `/api/snapshot`; SPAWN / TICK / KILL / DOUBLE CLAIM / EXPLAIN; 23505 overlay |
| `web/styles.css` | Dark high-contrast 1080p (Oswald + IBM Plex Mono, ember/gold) |
| `tests/test_api.py` | httpx via Starlette/FastAPI `TestClient` (ASGI). Spawn, tick, kill, continue, 23505, explain, `/` |
| `docs/agent_reports/api_ui.md` | This report |

## Runtime wiring

- Store: `PHOENIX_DATABASE_URL` → `CrdbStore` if import works; else kernel `MemoryStore`; else `FallbackMemoryStore`.
- One tick = reaper `steal_expired` **or** claim open work, then **one** step (kernel `WorkerCycle.tick` when present).
- Kill: drop `owner_id`, expire lease. Row remains.
- Double-claim: two workers; live lease → **SQLSTATE 23505** (never 40001).
- Explain: `Auditor().explain()` (skill `triaging-live-sql-activity` + MCP or stub). Snapshot keeps `last_explain`.

## UI (video)

- Title: **PHOENIX — Kill the agent. The work does not die.**
- Chips: **CRDB VECTOR INDEX · Managed MCP · AWS Lambda/S3** with **local stand-in** when offline.
- Table: work id, state, owner, epoch, lease, next step.
- Buttons: SPAWN WORK, TICK, KILL, DOUBLE CLAIM, EXPLAIN.
- VECTOR RETRIEVE (playbooks + episodes), TIME-TRAVEL (`AS OF SYSTEM TIME`), EXPLAIN JSON, live log.
- DOUBLE CLAIM with 23505 → full-screen **SQLSTATE 23505 unique_violation**.

## How to run

```bash
cd /Volumes/Seagate/Coding\ Compete/projects/cockroachdb-ai-hackathon/phoenix
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
export PHOENIX_SEED=42
phoenix
# equivalent:
# .venv/bin/python -m phoenix.api
# uvicorn phoenix.api:app --host 127.0.0.1 --port 8787
```

Open http://127.0.0.1:8787/

Demo beat: **SPAWN WORK** → **TICK** (STORE / RETRIEVE / ACT) → **KILL** → **TICK** (epoch++, AS OF, next step) → **DOUBLE CLAIM** (23505) → **EXPLAIN**.

## Pytest

```bash
cd /Volumes/Seagate/Coding\ Compete/projects/cockroachdb-ai-hackathon/phoenix
.venv/bin/python -m pytest
# API only:
.venv/bin/python -m pytest tests/test_api.py -q
```

Verified this turn: **30 passed** (including `tests/test_api.py`).

`TestClient` is used because current httpx `ASGITransport` is async-only (`__aenter__`); Starlette `TestClient` is the sync httpx ASGI client.

## Notes for orchestrator

- Kernel was missing at start; shims stay in `worker.py` only. With kernel present, API uses `MemoryStore` + `WorkerCycle` (refund steps `validate` / `refund` / `notify`).
- Auditor stub returns `skill` as a **string**; API emit / UI tolerate string or object.
- No Bedrock. No secrets committed.

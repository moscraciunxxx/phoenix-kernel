# Phoenix file contract — do not collide

Root: `/Volumes/Seagate/Coding Compete/projects/cockroachdb-ai-hackathon/phoenix/`

## Ownership

| Agent | May write | Must not touch |
|---|---|---|
| SCHEMA | `schema/**`, `tests/test_schema.py` | `src/`, `web/` |
| KERNEL | `src/phoenix/store.py`, `src/phoenix/memory_store.py`, `src/phoenix/kernel.py`, `src/phoenix/outbox.py`, `src/phoenix/embed.py`, `src/phoenix/models.py`, `tests/test_kernel.py`, `tests/test_outbox.py` | `web/`, `schema/` after first read |
| TOOLS | `src/phoenix/mcp_client.py`, `src/phoenix/ccloud_cli.py`, `src/phoenix/skills_runtime.py`, `src/phoenix/auditor.py`, `tests/test_tools.py` | kernel files except imports |
| API_UI | `src/phoenix/api.py`, `src/phoenix/worker.py`, `src/phoenix/reaper.py`, `web/**`, `tests/test_api.py` | schema/, kernel internals rewrite |
| DOCS | `README.md`, `docs/ARCHITECTURE.md`, `docs/SUBMISSION.md`, `docs/STORYBOARD.md`, `LICENSE` | `src/` |

Orchestrator may edit any file to integrate.

## Shared types (`src/phoenix/models.py`)

```python
TENANT_DEMO = "t_acme"
KINDS = ("refund", "death")

# Work.state: open | running | done | failed | compensating
# Step.status: pending | done | skipped
# Outbox.status: pending | sent | failed
```

## Kernel API (KERNEL owns)

```python
class Store(Protocol):
    def claim(self, work_id: str, worker_id: str, now, lease_s: int = 15) -> ClaimResult: ...
    def heartbeat(self, work_id: str, worker_id: str, epoch: int, now, lease_s: int = 15) -> bool: ...
    def steal_expired(self, worker_id: str, now, lease_s: int = 15) -> list[ClaimResult]: ...
    def as_of_steps(self, work_id: str, ts) -> list[Step]: ...
    def retrieve_playbooks(self, tenant_id: str, kind: str, query: str, k: int = 3) -> list[PlaybookHit]: ...
    def retrieve_episodes(self, tenant_id: str, kind: str, query: str, k: int = 3) -> list[EpisodeHit]: ...
    def append_act(self, act: Act) -> None: ...
    def enqueue_outbox(self, item: OutboxItem) -> None: ...
    def drain_outbox(self, limit: int = 10) -> list[OutboxItem]: ...
    def mark_outbox_sent(self, id: str) -> None: ...
    def reject_stale_act(self, work_id: str, epoch: int) -> bool: ...  # True if rejected

class ClaimResult:
    ok: bool
    sqlstate: str | None   # "23505" on unique race
    work: Work | None
    resurrected: bool
    as_of: list[Step]
    as_of_source: str | None  # "as_of" | "fallback"
```

`MemoryStore` implements `Store` for local demo + tests (simulate 23505).
`CrdbStore` implements `Store` when `PHOENIX_DATABASE_URL` is set.

## HTTP (`api.py`)

- `GET /health`
- `GET /api/snapshot` — works, acts, outbox, last explain
- `POST /api/work` `{kind, payload}` — create open work + embed
- `POST /api/tick` — spawn/reap one worker cycle
- `POST /api/kill/{work_id}` — drop owner, expire lease (chaos)
- `POST /api/double-claim/{work_id}` — two claimers, return both sqlstates
- `POST /api/explain` — auditor MCP or stub
- `GET /` serves `web/`

## Env

- `PHOENIX_DATABASE_URL` optional
- `PHOENIX_MCP_TOKEN` optional
- `PHOENIX_CLUSTER_ID` optional
- `PHOENIX_CCLOUD_BIN` optional
- `PHOENIX_SEED=42`

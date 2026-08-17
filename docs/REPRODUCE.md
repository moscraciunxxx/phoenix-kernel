# Reproduce Phoenix locally

Judges and reviewers: this path uses the in-process `MemoryStore`. It implements the same `Store` protocol as `CrdbStore` (claim race → SQLSTATE **23505**, epoch fencing, `AS OF` step reconstruction, dual vector retrieve, outbox). No AWS, no CockroachDB Cloud, and no secrets are required.

Product root: the `phoenix/` directory of this repository.

Public source: <https://github.com/moscraciunxxx/phoenix-kernel>

## 0. Prerequisites

- Python 3.11+ (`python3 --version`)
- `pip` (comes with the venv)
- Optional: `curl` for the HTTP demo beat

## 1. Virtualenv + install

```bash
cd phoenix
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

Confirm the CLI exists:

```bash
phoenix --help 2>/dev/null || python -c "import phoenix, phoenix.api; print(phoenix.__version__)"
```

## 2. Tests

```bash
pytest
```

Expect a green suite under `tests/` (`test_api`, `test_kernel`, `test_outbox`, `test_schema`, `test_tools`). `test_api.py::test_spawn_tick_kill_continue_and_23505` is the same beat as the UI.

## 3. Run the API on :8787

```bash
phoenix
# equivalent:
# uvicorn phoenix.api:app --host 127.0.0.1 --port 8787
# or: ./scripts/run_local.sh
```

- UI: <http://127.0.0.1:8787/>
- Health: <http://127.0.0.1:8787/health>
- OpenAPI: <http://127.0.0.1:8787/api/docs>

`GET /health` reports `"store": "memory"` when `PHOENIX_DATABASE_URL` is unset, and `"mcp": "local stand-in"` when `PHOENIX_MCP_TOKEN` is unset.

If a local `phoenix/.env` sets `PHOENIX_DATABASE_URL`, the API loads it at import and `/health` will show `"store": "crdb"`. That is fine, but **`POST /api/tick` may claim some other open row** already in the cluster. For a single-work MemoryStore beat, comment out `PHOENIX_DATABASE_URL` (do not commit `.env`) and restart `phoenix`.

## 4. Demo beat — SPAWN → TICK → KILL → TICK → DOUBLE CLAIM → EXPLAIN

Leave the server running. In another shell:

```bash
BASE=http://127.0.0.1:8787

# SPAWN — create refund work (UI: IGNITE MISSION)
SPAWN=$(curl -sS -X POST "$BASE/api/work" \
  -H 'Content-Type: application/json' \
  -d '{"kind":"refund","payload":{"checkout_id":"co_demo","reason":"stuck_checkout"}}')
echo "$SPAWN"
WORK_ID=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["work"]["id"])' <<<"$SPAWN")
echo "work_id=$WORK_ID"

# TICK — claim, retrieve playbooks+episodes, first idempotent step (UI: NEW SLEEVE / HEARTBEAT)
curl -sS -X POST "$BASE/api/tick" | python3 -m json.tool

# KILL — drop owner, expire lease (UI: BURN SLEEVE)
curl -sS -X POST "$BASE/api/kill/$WORK_ID" | python3 -m json.tool

# TICK — successor steals, epoch++, AS OF reconstruct, continue (not restart)
curl -sS -X POST "$BASE/api/tick" | python3 -m json.tool

# DOUBLE CLAIM — two claimers; loser is SQLSTATE 23505, never 40001 (UI: TWO SOULS)
curl -sS -X POST "$BASE/api/double-claim/$WORK_ID" | python3 -m json.tool

# EXPLAIN — Auditor: Managed MCP or honest stub + Skills runtime + ccloud backup list (UI: AUDIT CORE)
curl -sS -X POST "$BASE/api/explain" | python3 -m json.tool
```

### What to look for

| Beat | Signal |
|---|---|
| SPAWN | `ok: true`, new `works` row, `state` open, `epoch` 0, no live owner |
| TICK #1 | `resurrected` false (or equivalent first claim), playbook hits, step 0 (`validate`) |
| KILL | `killed: true`, owner cleared / lease expired |
| TICK #2 | `resurrected` true, `epoch` ≥ 2, next step is **not** a restart at step 0 |
| DOUBLE CLAIM | one claim `ok`, `sqlstates` includes **`23505`**, does **not** include `40001` |
| EXPLAIN | `ok: true`; skill name `triaging-live-sql-activity`; `ccloud` **list** (no backup create) |

UI mapping if you click instead of curl:

| Beat | Button |
|---|---|
| SPAWN | **IGNITE MISSION** |
| TICK | **NEW SLEEVE / HEARTBEAT** |
| KILL | **BURN SLEEVE** |
| DOUBLE CLAIM | **TWO SOULS** |
| EXPLAIN | **AUDIT CORE** |

## 5. Optional — live CockroachDB Cloud

Only if you already have a Basic cluster and a SQL connection string. Do **not** put the URL in git.

```bash
cp .env.example .env
# edit .env — set PHOENIX_DATABASE_URL (and optionally PHOENIX_MCP_TOKEN, PHOENIX_CLUSTER_ID)
python scripts/apply_schema.py
phoenix
```

`GET /health` should then report the CRDB store. Cluster id `senior-furseal` / GCP `us-west2` is documented in `.env.example` and `docs/CONNECT.md`. AWS Lambda + S3 + EventBridge (intended `us-east-2`) are a separate deploy; local `:8787` is the judge-reproducible path.

## Environment (all optional)

| Variable | Purpose |
|---|---|
| `PHOENIX_DATABASE_URL` | CRDB URL; omit → `MemoryStore` |
| `PHOENIX_MCP_TOKEN` | Managed MCP bearer; omit → EXPLAIN stub |
| `PHOENIX_CLUSTER_ID` | `mcp-cluster-id` / cluster target |
| `PHOENIX_CCLOUD_BIN` | Path to `ccloud` |
| `PHOENIX_SEED` | Default `42` — deterministic embeds |

## Optional — public demo (already deployed)

A live Function URL (not required to reproduce from this README):

`https://jlop4vgbg7pbllr3mmsrd4raam0cofso.lambda-url.us-east-2.on.aws/`

`GET /health` has returned `store=crdb`, `mcp=local stand-in`. Cold start may take ~15s.

## Honest limits

- Offline MCP is a labeled stub. Live MCP needs token + cluster id.
- There is no `ccloud cluster backup create` in this product.
- YouTube demo URL is not published yet.
- Do not commit `.env` or `phoenix-deploy_accessKeys.csv`.

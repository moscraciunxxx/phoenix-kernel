# Connect Phoenix to senior-furseal

Cluster **senior-furseal** is live.

| | |
|---|---|
| Cluster id | `e2f381a9-e068-487b-a94d-36230e753cff` |
| Plan | Basic |
| Cloud | **Google Cloud `us-west2`** (not AWS). That is fine. AWS is used for Lambda + S3 in `us-east-2`. |
| Allowlist | `0.0.0.0/0` (open) |
| CA cert | `~/.postgresql/root.crt` (already downloaded) |
| MCP (Cursor/Copilot) | configured — that is for **your editor**, not the Phoenix Auditor |

## What I still need from you (one paste)

The Cloud **Connect** panel shows two different things:

1. **MCP JSON** — you already sent this. Good for Copilot. Not enough for SQL.
2. **Connection string** (General / SQL) — looks like  
   `postgresql://USER:PASSWORD@xxxx.gcp-us-west2.cockroachlabs.cloud:26257/defaultdb?sslmode=verify-full`

Click **Connect** on the cluster → **Connection string** tab (not MCP) → copy the URL.

Then either:

- paste it here in chat, or
- put it in `phoenix/.env` as `PHOENIX_DATABASE_URL=...`

I will apply `schema/001_init.sql` + seed playbooks and flip the demo from in-memory to live CRDB.

## Optional: MCP API key for the Auditor agent

VS Code OAuth does not travel into Lambda. For the running app:

Cloud Console → **Access** / service accounts → create a key →  
`PHOENIX_MCP_TOKEN=CCDB1_...`

Until then, EXPLAIN uses a stub that still names the skill + ANN SQL.

## AWS (`us-east-2` console is already open)

I cannot deploy from this Mac: **no AWS CLI and no access keys**. Console login is not CLI login.

After SQL works, we deploy:

- S3 bucket for the UI
- Lambda Function URL for `/api/*`
- EventBridge 10s tick

Or create an IAM user with Lambda/S3/EventBridge/SSM and install `aws` CLI.

## Local env paths (judge / offline)

| Path | Role |
|---|---|
| `phoenix/.env.example` | Template. Omit `PHOENIX_DATABASE_URL` → `MemoryStore`. |
| `phoenix/.env` | Local secrets (gitignored). Loaded by the API and `scripts/apply_schema.py`. |
| `phoenix/schema/001_init.sql` | Tables + indexes. Applied only when a DSN is set. |
| `phoenix/schema/002_seed.sql` | Demo playbooks. Applied only when a DSN is set. |
| `phoenix/scripts/apply_schema.py` | `psycopg` apply of the two SQL files to `PHOENIX_DATABASE_URL`. |
| `phoenix/scripts/run_local.sh` | Activate `.venv`, `PHOENIX_SEED=42`, run `phoenix` on `127.0.0.1:8787`. |
| `phoenix/scripts/check_env.py` | Prints store mode (memory vs crdb), python, pytest, schema presence. |

```bash
cd phoenix
python3 -m venv .venv
.venv/bin/python -m pip install -U pip
.venv/bin/pip install -e ".[dev]"
.venv/bin/python scripts/check_env.py
./scripts/run_local.sh
```


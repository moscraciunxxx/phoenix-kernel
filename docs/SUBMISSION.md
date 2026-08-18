# Phoenix — Devpost submission pack

Paste-ready fields for **CockroachDB × AWS Hackathon — Build with Agentic Memory**.  
Deadline context: 2026-08-18 17:00 ET.

---

## Name

**Phoenix**

---

## Tagline

**Kill the agent. The work does not die.**

---

## Description

*(store / retrieve / act — paste into project description)*

Phoenix is a **resurrection kernel** for agent work. Workers are disposable processes; durable state lives in CockroachDB. The demo domain is a stuck checkout refund—not a chat UI.

**STORE.** Creating work embeds the payload, opens a `works` row, and seeds the path for step/act/outbox records. Playbooks and past episodes already live in two distributed vector indexes keyed by `tenant_id` and `kind`. Side effects go through an **outbox** so a dead worker cannot strand “almost sent” notifications.

**RETRIEVE.** On claim, the worker runs dual vector retrieve: **playbooks** (what procedure fits this refund) and **episodes** (what happened on similar cases). Prefix filters are equality/IN only. Separately, the **Auditor** retrieves operational truth via **Managed MCP** (`explain_query`, `get_table_schema`, `show_running_queries`) and stamps the latest **managed** backup id from `ccloud cluster backup list`—not a fabricated backup create.

**ACT.** Under a live lease and **epoch**, the worker appends idempotent steps (`UNIQUE (work_id, step_no)`) and acts. Kill the owner: lease expires, reaper steals, **epoch increments**, successor reconstructs the ledger with **`AS OF SYSTEM TIME last_commit_ts`**, then continues. Two claimers racing yield SQLSTATE **23505** on the loser—ownership is a constraint, not a hope. Stale epoch ACT is rejected.

**AWS.** Worker, Reaper, and Auditor run as **Lambda** (Function URLs); static UI on **S3**; **EventBridge** ~10s tick. Embeddings are in-process. Local mode uses the same `Store` protocol with `MemoryStore` and `POST /api/tick`.

**Honest limits.** No `ccloud backup create`. MCP stub when offline. Basic Cloud cluster. Changefeeds-as-scheduler, multi-region survival, and shadow replay are **VISION only**, not shipped.

*Built for the official criteria: Agentic Memory Design, Technological Implementation, Real-World Impact, Product Readiness, Creativity & Originality.*

---

## CockroachDB tools + how

| Tool | How Phoenix uses it |
|---|---|
| **Distributed Vector Indexing** | Two indexes: `playbooks(tenant_id, kind, embedding)` and `episodes(tenant_id, kind, embedding)`, cosine. Agent retrieves both on claim to choose the next refund/compensation step. Leases are a separate SQL path—not vectorized. |
| **Managed MCP** | Runtime **Auditor** (Lambda/local) with service-account bearer + `mcp-cluster-id`. Calls `explain_query`, `get_table_schema`, `show_running_queries` after races / retrieves. Read-only. Not a Cursor MCP session. |
| **Agent Skills (runtime)** | Auditor loads `triaging-live-sql-activity` or `cockroachdb-sql` and **executes** the skill’s inspection via MCP. `npx skills add` alone does not count. |
| **ccloud** | `cluster backup list -o json` and `cluster info -o json` to stamp managed backup identity. Weak SA `cluster create` shows **403**. No `cluster backup create`. |

Memory layer: CockroachDB Cloud **Basic** cluster `senior-furseal` (**GCP us-west2**) when live; AWS compute is Lambda (us-east-2) + S3. `MemoryStore` for offline kernel demos with the same invariants (23505, epoch, AS OF simulation, dual retrieve).

---

## AWS + how

| Service | How |
|---|---|
| **Lambda** | Function URLs for API / Worker tick / Reaper / Auditor. Mortal compute; all ownership in CRDB. |
| **S3** | Hosts static demo UI / artifacts for the public URL. |
| **EventBridge** | ~10s schedule invokes ticks (claim, steal, audit). Local substitute: `POST /api/tick`. |

No Bedrock. Embeddings in-process (deterministic hash or MiniLM).

---

## Judging criteria — how we map

Use these **exact** criterion names on Devpost.

### Agentic Memory Design

Work, steps, acts, playbooks, episodes, and outbox are the agent’s memory—not chat transcripts. Dual vector indexes separate procedure memory from episodic memory. Resurrection uses `AS OF SYSTEM TIME` so memory is temporal, not a full restart. Epoch fencing keeps ACT consistent with ownership history.

### Technological Implementation

SQLSTATE **23505** for exclusive claim races; epoch on steal; idempotent steps; real or simulated `AS OF` reconstruct; Managed MCP + Skills at runtime; honest `ccloud backup list`; Lambda + S3 + EventBridge; pytest-covered `Store` protocol with `MemoryStore` / `CrdbStore`.

### Real-World Impact

Checkout refunds and compensations are exactly where “agent died mid-flow” costs money and support load. At-most-one owner and outbox drain are production patterns: cattle compute, durable work. Auditable EXPLAIN and managed backup stamp support ops review after chaos.

### Product Readiness

One-command local path: `venv` → `pip install -e ".[dev]"` → `pytest` → `uvicorn` / `phoenix` on **:8787**. Env vars documented. Offline MCP stub. Public Lambda Function URL verified (`store=crdb`, MCP stand-in). MIT license. Honest limitations listed—no fake ccloud verbs. See [REPRODUCE.md](REPRODUCE.md).

### Creativity & Originality

Inversion of the usual agent demo: **kill the agent on purpose** and score the system when the process is gone. Memory is the kernel; UI is a window onto rows and SQLSTATEs. Full OS (changefeeds as scheduler, multi-region, shadow replay) is narrated as vision around a shipped Research slice—not vapor features in the binary.

---

## Demo URL strategy

| Placement | What to put |
|---|---|
| **Required public form field** | Public HTTPS demo URL. Password gate is OK if the form accepts it—e.g. `https://…` with gate page. |
| **Additional Info** | **Hot URL** (direct app if different from gate), username/password or magic link, cluster region note, and “local fallback: clone + README setup”. |

Judges should reach a running Phoenix UI without private repo hunting. Prefer S3 + Lambda Function URL or equivalent always-on path for the freeze window.

**Suggested Additional Info blurb:**

```
Demo (hot): https://jlop4vgbg7pbllr3mmsrd4raam0cofso.lambda-url.us-east-2.on.aws/
Login: none (public Function URL)
Region: AWS Lambda us-east-2; CockroachDB Cloud Basic cluster senior-furseal (GCP us-west2)
If cold start: wait ~15s and refresh; or POST /api/tick after open.
MCP: live if configured; else EXPLAIN stub — kernel invariants still real in MemoryStore/CRDB.
Video: https://youtu.be/Y7eur8NxzlM (2:00; VoiceBank clone + live UI; set Unlisted/Public in Studio if still private)
GitHub: https://github.com/moscraciunxxx/phoenix-kernel
```

---

## Video

| Field | Value |
|---|---|
| Hosting | **Public YouTube** |
| Length | **Under 3 minutes** (storyboard targets **2:55**) |
| Must show | STORE → RETRIEVE → ACT by ~0:25; KILL; **23505**; MCP EXPLAIN; **AS OF** pane |
| Script | [STORYBOARD.md](STORYBOARD.md) |

YouTube title suggestion: `Phoenix — Kill the agent. The work does not die. | CockroachDB × AWS`

---

## Built with (optional Devpost tags)

CockroachDB, Distributed Vector Indexing, Managed MCP, Agent Skills, ccloud, AWS Lambda, Amazon S3, Amazon EventBridge, Python, FastAPI, psycopg

---

## Links checklist before submit

- [x] Public GitHub repo (MIT) — https://github.com/moscraciunxxx/phoenix-kernel  
- [x] Demo URL in required field — Lambda Function URL (verified 200, `/health` `store=crdb`)  
- [x] Hot URL in Additional Info — same Function URL; no login  
- [x] YouTube 2:00 https://youtu.be/Y7eur8NxzlM (Studio upload complete; visibility may still be private until wizard is finished)  
- [x] Criterion writeups aligned with official names  
- [x] No claim of `ccloud backup create` or multi-region ship  
- [x] Local reproduce path: `phoenix/docs/REPRODUCE.md`  

## Remaining REPLACE_* / TBD fields

| Field | Status |
|---|---|
| Public demo URL | `https://jlop4vgbg7pbllr3mmsrd4raam0cofso.lambda-url.us-east-2.on.aws/` (verified) |
| Hot URL | same as demo; no password |
| Demo login | none (public Function URL) |
| YouTube URL | https://youtu.be/Y7eur8NxzlM (2:00; Studio upload; finish Unlisted/Public if still private) |
| Public GitHub URL | https://github.com/moscraciunxxx/phoenix-kernel |

Local fallback: `http://127.0.0.1:8787/` after [REPRODUCE.md](REPRODUCE.md). 

---

## Short abstract (≤500 chars, if needed)

Phoenix: resurrection kernel for agent refunds. CRDB owns work, dual vector memory (playbooks + episodes), epoch leases, AS OF reconstruct after kill. 23505 on claim races. Auditor uses Managed MCP + Skills; ccloud lists managed backups. AWS Lambda, S3, EventBridge. Kill the agent—the work does not die.

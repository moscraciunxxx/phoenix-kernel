# Phoenix — Devpost 29613 paste pack

**Hackathon:** CockroachDB × AWS Hackathon — Build with Agentic Memory  
**Site:** https://cockroachdb-ai.devpost.com/  
**Manage:** https://devpost.com/submit-to/29613-cockroachdb-x-aws-hackathon-build-with-agentic-memory/manage/submissions  
**Create form (live step 1 only):** https://devpost.com/software/new  
**Deadline:** 18 Aug 2026 17:00 ET / 14:00 PDT (Safari manage: “21 more hours to deadline” at extract time)

Do **not** submit until every `[BLOCKED]` row below is a real public URL. This file is a paste pack, not a submitted project.

Sources: live Safari 2026-08-17 (logged in as **moscraciunxxx** / VITALIE CERVINSCHI), official update [See the questions before the final exam](https://cockroachdb-ai.devpost.com/updates/45545-see-the-questions-before-the-final-exam), Official Rules §4–§6, [SUBMISSION.md](SUBMISSION.md).

---

## Live Safari form (what is actually on screen)

Read 2026-08-17 via `text of tab` / `source of tab` after bringing the tab frontmost. JavaScript-from-Apple-Events is off; inactive tabs returned empty text.

### Manage / submissions (challenge 29613)

- Logged **in**: nav avatar `moscraciunxxx`, **Log out**, Mixpanel `distinct_id` 10425891, display name **VITALIE CERVINSCHI**.
- Home also shows **You're registered for this hackathon.** + Unregister / Edit registration questions.
- **My hackathon projects** blank: “Start a Project to begin your submission and invite teammates”.
- **Create project** is a POST + reCAPTCHA to the manage URL (not a GET). **Import from portfolio** → `/select/software`.
- No Phoenix (or any) project listed. Gallery unpublished (3618 participants).

### `https://devpost.com/software/new` (new tab; not submitted)

Mixpanel: `Started Software Form` / `step: software name`.

| Live field | Required | Limit | Paste |
|---|---|---|---|
| **What's your project called?** `software[name]` `#software_name` | yes | 60 characters | `Phoenix` (7) |
| Import from GitHub | optional | — | skip until public repo exists (`/software/add`) |
| hidden `software[tag_list]` | — | — | filled later as Built With |
| reCAPTCHA | yes to POST `/software` | — | **do not submit this step empty** |

Later editor pages (tagline, story, video, demo, repo, challenge questions) are **not** on this first step. They appear after a named project exists. Official update + rules list those fields below so they can be pasted when the editor unlocks. Challenge-specific questions attach after **Submit to** 29613.

---

## Standard project fields (official “exam questions”)

### 1. Project name

```
Phoenix
```

### 2. Tagline

```
Kill the agent. The work does not die.
```

38 characters.

### 3. Description / The Story / “how your agent stores, retrieves, and acts on memory”

Paste as-is:

```
Phoenix is a resurrection kernel for agent work. Workers are disposable processes; durable state lives in CockroachDB. The demo domain is a stuck checkout refund—not a chat UI.

STORE. Creating work embeds the payload, opens a works row, and seeds the path for step/act/outbox records. Playbooks and past episodes already live in two distributed vector indexes keyed by tenant_id and kind. Side effects go through an outbox so a dead worker cannot strand “almost sent” notifications.

RETRIEVE. On claim, the worker runs dual vector retrieve: playbooks (what procedure fits this refund) and episodes (what happened on similar cases). Prefix filters are equality/IN only. Separately, the Auditor retrieves operational truth via Managed MCP (explain_query, get_table_schema, show_running_queries) and stamps the latest managed backup id from ccloud cluster backup list—not a fabricated backup create.

ACT. Under a live lease and epoch, the worker appends idempotent steps (UNIQUE (work_id, step_no)) and acts. Kill the owner: lease expires, reaper steals, epoch increments, successor reconstructs the ledger with AS OF SYSTEM TIME last_commit_ts, then continues. Two claimers racing yield SQLSTATE 23505 on the loser—ownership is a constraint, not a hope. Stale epoch ACT is rejected.

AWS. Worker, Reaper, and Auditor run as Lambda (Function URLs); static UI on S3; EventBridge ~10s tick. Embeddings are in-process. Local mode uses the same Store protocol with MemoryStore and POST /api/tick.

Honest limits. No ccloud backup create. MCP stub when offline. Basic Cloud cluster. Changefeeds-as-scheduler, multi-region survival, and shadow replay are VISION only, not shipped.

Built for the official criteria: Agentic Memory Design, Technological Implementation, Real-World Impact, Product Readiness, Creativity & Originality.
```

Short abstract (≤500 chars, if a second box exists):

```
Phoenix: resurrection kernel for agent refunds. CRDB owns work, dual vector memory (playbooks + episodes), epoch leases, AS OF reconstruct after kill. 23505 on claim races. Auditor uses Managed MCP + Skills; ccloud lists managed backups. AWS Lambda, S3, EventBridge. Kill the agent—the work does not die.
```

### 4. Demo video URL (YouTube or Vimeo, public, < 3 min)

```
[BLOCKED — no video uploaded. Do not invent a YouTube URL.]
```

Title when it exists: `Phoenix — Kill the agent. The work does not die. | CockroachDB × AWS`  
Script: [VIDEO_SCRIPT.md](VIDEO_SCRIPT.md) / [STORYBOARD.md](STORYBOARD.md).

### 5. Functional demo app URL (required public field)

```
https://jlop4vgbg7pbllr3mmsrd4raam0cofso.lambda-url.us-east-2.on.aws/
```

Confirmed open in Safari as **PHOENIX Continuity Core**. No password gate.

### 6. Public code repository (MIT / Apache 2.0 visible on the repo)

```
[BLOCKED — no public phoenix repo under moscraciunxxx as of this read. Local tree is not a git remote. Do not paste a 404.]
```

LICENSE in-tree is MIT (Vitalie Cervinschi, 2026). After push: put the real `https://github.com/moscraciunxxx/<repo>` here and make the license visible in About.

### 7. Built With (tags)

```
CockroachDB
Distributed Vector Indexing
Managed MCP
Agent Skills
ccloud
AWS Lambda
Amazon S3
Amazon EventBridge
Python
FastAPI
psycopg
```

### 8. Images / architectural diagram (optional)

Export the mermaid in [ARCHITECTURE.md](ARCHITECTURE.md) as a PNG. Caption: Worker / Reaper / Auditor on Lambda; EventBridge tick; S3 UI; CockroachDB works/steps/playbooks/episodes/outbox; Managed MCP + Skills + ccloud list.

### 9. Additional info / testing instructions

```
Demo (hot): https://jlop4vgbg7pbllr3mmsrd4raam0cofso.lambda-url.us-east-2.on.aws/
Login: none (public Function URL)
Region: AWS Lambda us-east-2; CockroachDB Cloud Basic cluster senior-furseal (GCP us-west2)
If cold start: wait ~15s and refresh; or POST /api/tick after open.
MCP: live if configured; else EXPLAIN stub — kernel invariants still real in MemoryStore/CRDB.
Local fallback: clone the public repo → python3 -m venv .venv && source .venv/bin/activate → pip install -e ".[dev]" → pytest → uvicorn / phoenix
Video: [paste only after a real public YouTube/Vimeo URL exists]
```

### 10. Teammates

Solo: **VITALIE CERVINSCHI** (`moscraciunxxx`). No invites pending.

---

## Challenge-specific questions (rules + official update)

These are required on the 29613 submission even though they are not on `software/new` step 1.

### Which CockroachDB tools did you use, and how? (what did the agent actually do?)

Phoenix uses **all four** featured tools at **runtime** (not Cursor):

**Distributed Vector Indexing.** Two indexes: `playbooks(tenant_id, kind, embedding)` and `episodes(tenant_id, kind, embedding)`, cosine. On claim the worker retrieves both to pick the next refund/compensation step. Leases are a separate SQL path — not vectorized. Prefix filters are equality/IN only.

**CockroachDB Cloud Managed MCP Server.** The Auditor (Lambda or local) uses a service-account bearer + `mcp-cluster-id`. Read-only calls: `explain_query`, `get_table_schema`, `show_running_queries` after races / retrieves. Offline: deterministic MCP stub. Not an IDE MCP session.

**CockroachDB Agent Skills (runtime).** Auditor loads `triaging-live-sql-activity` or `cockroachdb-sql` and **executes** the skill’s inspection via MCP. `npx skills add` alone does not count.

**ccloud CLI (agent-ready).** `ccloud cluster backup list -o json` and `ccloud cluster info -o json` stamp managed backup identity. Weak SA `cluster create` is expected **403**. There is **no** `ccloud cluster backup create`.

Memory layer: CockroachDB Cloud Basic cluster `senior-furseal` (GCP us-west2) when live; AWS compute is Lambda us-east-2 + S3. `MemoryStore` offline with the same invariants (23505, epoch, AS OF simulation, dual retrieve).

### Which AWS services did you use, and how?

**AWS Lambda** — Function URLs for API, Worker tick, Reaper, Auditor. Mortal compute; ownership stays in CockroachDB.

**Amazon S3** — static demo UI / artifacts.

**Amazon EventBridge** — ~10s schedule invokes ticks (claim, steal, audit). Local substitute: `POST /api/tick`.

No Bedrock. Embeddings in-process (deterministic hash or MiniLM).

### Optional: feedback on CockroachDB AI tools

```
Managed MCP is usable as a runtime Auditor (EXPLAIN / schema / running queries) once a service-account token exists — that is a different product from the Cursor snippet. ccloud’s noun-verb JSON is clean for backup list / cluster info; backup create is not a verb we could honestly call, so we list managed backups only. Vector indexes with tenant+kind prefixes work when filters stay equality/IN; we kept leases off the vector path on purpose.
```

---

## Judging-criteria paste

Home page labels vs Official Rules §6 (equally weighted). Paste the pair the live challenge question uses.

| Home page | Official Rules / SUBMISSION.md |
|---|---|
| Agentic Memory Design | Agentic Memory Design |
| Technical Implementation | Technological Implementation |
| Real-World Impact | Real-World Impact |
| Production Readiness | Product Readiness |
| Creativity & Originality | Creativity & Originality |

**Agentic Memory Design.** Work, steps, acts, playbooks, episodes, and outbox are the agent’s memory—not chat transcripts. Dual vector indexes separate procedure memory from episodic memory. Resurrection uses `AS OF SYSTEM TIME` so memory is temporal, not a full restart. Epoch fencing keeps ACT consistent with ownership history.

**Technological / Technical Implementation.** SQLSTATE **23505** for exclusive claim races; epoch on steal; idempotent steps; real or simulated `AS OF` reconstruct; Managed MCP + Skills at runtime; honest `ccloud backup list`; Lambda + S3 + EventBridge; pytest-covered `Store` protocol with `MemoryStore` / `CrdbStore`.

**Real-World Impact.** Checkout refunds are where “agent died mid-flow” costs money and support load. At-most-one owner and outbox drain are production patterns: cattle compute, durable work. Auditable EXPLAIN and managed backup stamp support ops review after chaos.

**Product / Production Readiness.** Local path: `venv` → `pip install -e ".[dev]"` → `pytest` → `uvicorn` / `phoenix`. Env vars documented. Offline MCP stub. Public Function URL. MIT. Honest limitations — no fake ccloud verbs.

**Creativity & Originality.** Kill the agent on purpose and score the system when the process is gone. Memory is the kernel; UI is a window onto rows and SQLSTATEs. Full OS (changefeeds as scheduler, multi-region, shadow replay) is narrated as vision around a shipped Research slice.

---

## Submit gate (honest)

| Artifact | Status 2026-08-17 |
|---|---|
| Logged-in Devpost account registered for 29613 | yes (`moscraciunxxx`) |
| Devpost project created / submitted | **no** |
| Public GitHub + visible MIT | **no** |
| Public demo HTTPS | yes — Lambda Function URL above |
| Public YouTube/Vimeo < 3 min | **no** — do not invent |
| VoiceBank VO samples | yes — `phoenix/demo/vo/` (not the uploaded video) |

**Submit did not happen.** Creating the project POSTs reCAPTCHA and would open a half-empty draft without repo or video. Instructions: do not submit a half-empty form. After repo + video exist, paste this pack into the live editor and submit before 18 Aug 2026 17:00 ET.

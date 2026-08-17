# Phoenix Architecture

**Product:** Phoenix — resurrection kernel for agents  
**Shipped slice:** Research kernel (store / retrieve / act / kill / resurrect)  
**Narrated only:** Full OS (changefeeds, multi-region, shadow replay) — see end of this document

---

## One-sentence model

Workers are cattle. The work is a row. Death is a timestamp. Continuity is a CockroachDB transaction.

---

## Kernel diagram

```mermaid
flowchart TB
  subgraph clients["Clients"]
    UI["Demo UI / web/"]
    API["FastAPI — phoenix.api"]
  end

  subgraph aws["AWS runtime"]
    EB["EventBridge ~10s"]
    LW["Lambda: Worker tick"]
    LR["Lambda: Reaper tick"]
    LA["Lambda: Auditor"]
    S3["S3 static / artifacts"]
  end

  subgraph kernel["Kernel — Store protocol"]
    CL["claim / heartbeat"]
    ST["steal_expired"]
    ASOF["as_of_steps — AS OF SYSTEM TIME"]
    RET["retrieve_playbooks / retrieve_episodes"]
    ACT["append_act + reject_stale_act"]
    OB["enqueue / drain / mark outbox"]
  end

  subgraph crdb["CockroachDB Cloud Basic — AWS region"]
    W["works — owner, epoch, lease_expires_at, last_commit_ts"]
    S["steps — UNIQUE work_id, step_no"]
    A["acts — fenced by epoch"]
    P["playbooks — VECTOR index tenant_id, kind, embedding"]
    E["episodes — VECTOR index tenant_id, kind, embedding"]
    O["outbox — pending | sent | failed"]
  end

  subgraph tools["Featured tools at runtime"]
    MCP["Managed MCP — explain_query, get_table_schema, show_running_queries"]
    SK["Skills runtime — triaging-live-sql-activity / cockroachdb-sql"]
    CC["ccloud — backup list -o json, cluster info; create → 403"]
  end

  UI --> API
  S3 --> UI
  EB --> LW
  EB --> LR
  EB --> LA
  API --> CL
  API --> ST
  API --> ASOF
  API --> RET
  API --> ACT
  API --> OB
  LW --> CL
  LW --> RET
  LW --> ACT
  LW --> OB
  LR --> ST
  LA --> MCP
  LA --> SK
  LA --> CC
  SK --> MCP
  CL --> W
  ST --> W
  ASOF --> S
  RET --> P
  RET --> E
  ACT --> A
  ACT --> S
  OB --> O
  MCP -.->|read-only| crdb
```

---

## Process roles

| Role | Responsibility | Mortality |
|---|---|---|
| **Worker** | `claim` open or stolen work → vector retrieve → append steps/acts → heartbeat → enqueue outbox | Disposable process / Lambda |
| **Reaper** | `steal_expired` when `lease_expires_at < now` → bump **epoch** → hand to a new worker | Disposable |
| **Auditor** | Skills load → MCP EXPLAIN / schema / running queries → stamp managed backup id via `ccloud backup list` | Disposable |

No role owns durable truth. Only CRDB rows do.

---

## Tables (kernel state)

| Table | Role |
|---|---|
| `works` | Work item: `kind` (refund / death), payload, state (`open` \| `running` \| `done` \| `failed` \| `compensating`), live owner, **epoch**, lease deadline, `last_commit_ts` |
| `steps` | Ordered ledger; **idempotent** via `UNIQUE (work_id, step_no)`; status `pending` \| `done` \| `skipped` |
| `acts` | Mutations under epoch fence; stale epoch → rejected |
| `playbooks` | Procedure memory; **C-SPANN / vector** on `(tenant_id, kind, embedding)` cosine |
| `episodes` | Outcome memory; second vector index, same prefix rules |
| `outbox` | Side-effects after commit; drain until `sent` |

**Prefix rule:** vector filters are equality / `IN` only on `tenant_id` and `kind`. Leases are not vector-indexed—open ownership is a SQL path, not a similarity path.

---

## Store protocol

Both backends implement the same surface:

- `MemoryStore` — local demo + pytest; simulates **23505** on claim races  
- `CrdbStore` — when `PHOENIX_DATABASE_URL` is set  

Key operations:

1. **`claim`** — at most one live owner; loser gets `sqlstate = "23505"`, `ok = false`  
2. **`heartbeat`** — owner + matching epoch extends lease  
3. **`steal_expired`** — reaper path; increments epoch; returns `ClaimResult` with `resurrected`  
4. **`as_of_steps`** — `AS OF SYSTEM TIME last_commit_ts` reconstructs the step ledger the dead worker committed  
5. **`retrieve_playbooks` / `retrieve_episodes`** — dual vector retrieve for tenant + kind  
6. **`append_act` / `reject_stale_act`** — epoch fence on ACT  
7. **Outbox** — enqueue with the work transaction boundary, drain asynchronously  

Resurrection is **not** “restart the agent.” It is: reconstruct committed steps at the last commit timestamp, then claim ownership at now with a higher epoch.

---

## AS OF path (resurrection)

```mermaid
sequenceDiagram
  participant W1 as Worker A
  participant CRDB as CockroachDB
  participant R as Reaper
  participant W2 as Worker B

  W1->>CRDB: claim(work) epoch=1
  W1->>CRDB: append steps 1..k, last_commit_ts=T
  Note over W1: process dies / POST /api/kill
  R->>CRDB: steal_expired — lease past, epoch:=2
  W2->>CRDB: claim at now, epoch=2
  W2->>CRDB: AS OF SYSTEM TIME T → steps 1..k
  W2->>CRDB: retrieve playbooks + episodes
  W2->>CRDB: append step k+1 with epoch=2
  Note over W2: stale ACT epoch=1 rejected
```

UI should show both panes: **before death** (owner A, epoch N) and **after** (owner B, epoch N+1, same work_id, reconstructed steps).

---

## Outbox

Side effects (notify, external refund call stubs) are not fire-and-forget from the worker process:

1. Worker commits step/act + **enqueue_outbox** in the durable path  
2. Later tick **drain_outbox** → attempt delivery → **mark_outbox_sent**  
3. Worker death does not lose unsent items; successor or any drain loop continues  

Status: `pending` → `sent` | `failed`.

---

## AWS deployment shape

```
EventBridge (rate ~10s)
    ├─► Worker Lambda  ──► CRDB Store + vectors
    ├─► Reaper Lambda  ──► steal_expired
    └─► Auditor Lambda ──► Skills → MCP; ccloud backup list
S3 ──► static web/ (or Function URL serves API + static)
```

- Function URLs for API if no ALB  
- Secrets: database URL, MCP token, cluster id (SSM / env)  
- Embeddings in-process (hash or MiniLM)—**no Bedrock**  

Local mode replaces EventBridge with `POST /api/tick` and the same kernel.

---

## Featured tools integration

### Managed MCP (Auditor)

- Headers: service-account bearer, `mcp-cluster-id`  
- Tools used: `explain_query`, `get_table_schema`, `show_running_queries`  
- Read-only; results appear on `GET /api/snapshot` as last explain  
- Offline: stub EXPLAIN so Product Readiness demos still work  

### Vector indexes

- **Playbooks:** “what procedure fits this refund?”  
- **Episodes:** “what happened last time we compensated a similar cart?”  
- Agent ACT chooses next step from both, under the current epoch  

### ccloud

- `cluster backup list -o json` → stamp latest managed backup id on audit/work metadata  
- `cluster info -o json` → identity check  
- Weak SA `cluster create` → **403** on purpose  
- No backup create verb invented  

### Skills runtime

Auditor loads skill text (e.g. triaging live SQL activity) and **runs** its checklist via MCP. Installation in a developer IDE is out of scope for scoring.

---

## Full OS around the Research slice

> **VISION — not shipped.** The Research kernel is the only code path that must run for the demo.

| Full OS idea | How the Research slice already points there | Not built |
|---|---|---|
| **Changefeeds as scheduler** | Work state transitions are already rows; ticks are external | Rangefeeds / changefeed → SQS/Lambda instead of EventBridge 10s |
| **Multi-region** | `tenant_id` prefixes on vectors and work; AWS-region Basic cluster | Surviving region takeover, follower reads for AS OF |
| **Shadow replay** | `as_of_steps` + act ledger exist | Dry-run epoch, non-owning replay, policy diffs |
| **Richer compensation OS** | Refund kind + outbox | Multi-step saga graph UI, human gate queues |

Narrate Full OS in README, video closing card, and this section. Do not imply changefeeds or multi-region are running in the demo binary.

---

## Invariants checklist (implementation)

| # | Invariant | SQL / mechanism |
|---|---|---|
| 1 | One live owner | Unique constraint → **23505** on race |
| 2 | Steal bumps epoch | `epoch = epoch + 1` on steal; ACT checks |
| 3 | Idempotent steps | `UNIQUE (work_id, step_no)` |
| 4 | Two vector paths | Separate playbooks / episodes indexes; leases elsewhere |
| 5 | Resurrection | `AS OF SYSTEM TIME last_commit_ts` then claim at now |

Never map unique_violation to serialization_failure (**40001**).

---

## Local vs cloud matrix

| Capability | Local (`MemoryStore`) | Cloud (`CrdbStore` + tools) |
|---|---|---|
| Claim / 23505 | Simulated | Real unique_violation |
| Epoch / AS OF | Simulated timestamps | Real `AS OF SYSTEM TIME` |
| Vectors | In-memory cosine | CRDB distributed vector indexes |
| MCP | Stub | Managed MCP live |
| ccloud | Skip or mock list | Real `backup list` |
| AWS tick | Manual `/api/tick` | EventBridge → Lambda |

---

## Related docs

- [SPEC.md](SPEC.md) — locked product invariants  
- [CONTRACT.md](CONTRACT.md) — file ownership and API  
- [SUBMISSION.md](SUBMISSION.md) — Devpost paste pack  
- [STORYBOARD.md](STORYBOARD.md) — video second-by-second  

# Phoenix demo video — second-by-second storyboard

**Target length:** 2:55 (under 3:00 hard limit)  
**Platform:** Public YouTube  
**Style notes (official tips):** Demo by **0:20–0:30**. **Name tools on screen** (lower-thirds / captions). **Show memory**—rows, vectors, SQLSTATE, AS OF—not voice-only narration. Prefer screen capture of the live UI + brief terminal panes over slides.

**On-screen title card (optional cold open 2s):**  
`Phoenix — Kill the agent. The work does not die.`

---

## 0:00–0:08 — Hook (no long intro)

| Time | Visual | Audio / caption |
|---|---|---|
| 0:00–0:03 | UI open on empty/refund board; title lower-third **Phoenix** | “Agents die. The work should not.” |
| 0:03–0:08 | Point at **work row** (not a chat bubble): state `open`, no owner | “Memory is the kernel. CockroachDB holds the work.” |

**Do not** spend this window on team bios or slide decks.

---

## 0:08–0:25 — STORE → RETRIEVE → ACT (must finish by ~0:25)

### STORE (0:08–0:14)

| Time | Visual | On-screen labels |
|---|---|---|
| 0:08–0:11 | `POST /api/work` or UI **SPAWN WORK** — payload stuck checkout | **STORE** |
| 0:11–0:14 | Snapshot: new `works` row + embedding path; outbox empty/pending | Work id visible; kind=`refund` |

**Say (tight):** “We store durable work—not a chat session.”

### RETRIEVE (0:14–0:20)

| Time | Visual | On-screen labels |
|---|---|---|
| 0:14–0:17 | UI **TICK** / worker claim; panel shows **playbook hits** | **RETRIEVE · playbooks vector** |
| 0:17–0:20 | **Episode hits** beside playbooks (two paths) | **RETRIEVE · episodes vector** |

**Caption (must name tools):**  
`Distributed Vector Indexing — playbooks + episodes`

### ACT (0:20–0:25)

| Time | Visual | On-screen labels |
|---|---|---|
| 0:20–0:25 | Steps appear `1..k` status done; owner set; epoch=1; lease countdown | **ACT · epoch fence** |

**Say:** “Act under a lease and epoch. Steps are idempotent.”

*Judges have now seen STORE / RETRIEVE / ACT inside the first half-minute.*

---

## 0:25–0:45 — KILL (chaos is the product)

| Time | Visual | On-screen labels |
|---|---|---|
| 0:25–0:30 | Click **Kill** / `POST /api/kill/{id}` — owner cleared, lease expired | **KILL** |
| 0:30–0:38 | Worker process gone (optional: terminal Ctrl-C of a local worker) | “Process is cattle.” |
| 0:38–0:45 | Same `work_id` still on board; state not deleted | Work row survives |

**Say:** “Kill the agent. The row remains.”

---

## 0:45–1:05 — Resurrection + AS OF

| Time | Visual | On-screen labels |
|---|---|---|
| 0:45–0:52 | `POST /api/tick` — Reaper steal; **epoch 1 → 2**; new owner | **STEAL · epoch++** |
| 0:52–1:00 | Split pane: reconstructed steps via **AS OF SYSTEM TIME** | **AS OF SYSTEM TIME** |
| 1:00–1:05 | Next step appends (k+1); no restart from step 1 | **Resurrection ≠ restart** |

**Show** timestamps / `last_commit_ts` if the UI exposes them—do not only narrate.

---

## 1:05–1:25 — 23505 claim race

| Time | Visual | On-screen labels |
|---|---|---|
| 1:05–1:12 | `POST /api/double-claim/{work_id}` or two claim buttons | **DOUBLE CLAIM** |
| 1:12–1:20 | Response JSON: winner `ok: true`; loser `sqlstate: "23505"` | **SQLSTATE 23505** |
| 1:20–1:25 | Caption: unique_violation—not 40001 | **Not 40001** |

**Say:** “One live owner. The database enforces it.”

---

## 1:25–1:55 — Managed MCP + Skills (runtime)

| Time | Visual | On-screen labels |
|---|---|---|
| 1:25–1:32 | `POST /api/explain` / Auditor panel | **Auditor** |
| 1:32–1:42 | EXPLAIN / schema / running queries text | **Managed MCP** · `explain_query` |
| 1:42–1:50 | Skill name visible in log: e.g. triaging-live-sql-activity | **Agent Skills (runtime)** |
| 1:50–1:55 | If stub: label **MCP stub (offline)** honestly | Live vs stub |

**Caption:** `Managed MCP + Skills — runtime Auditor, not Cursor`

---

## 1:55–2:15 — ccloud backup list (honest)

| Time | Visual | On-screen labels |
|---|---|---|
| 1:55–2:05 | Terminal or panel: `ccloud cluster backup list -o json` | **ccloud · backup list** |
| 2:05–2:10 | Managed backup id stamped on audit/work | Latest backup id on screen |
| 2:10–2:15 | Flash: `cluster create` → **403** (or caption “no backup create”) | **No backup create** |

**Say:** “We list managed backups. We do not invent CLI verbs.”

---

## 2:15–2:35 — AWS shape (quick, visual)

| Time | Visual | On-screen labels |
|---|---|---|
| 2:15–2:25 | Simple diagram card (3–4s): EventBridge → Lambda → CRDB; S3 UI | **AWS Lambda · S3 · EventBridge** |
| 2:25–2:35 | Back to live UI snapshot: works / acts / outbox | Outbox **sent** or **pending** |

**Say:** “Compute on Lambda. Memory in CockroachDB. Tick on EventBridge.”

---

## 2:35–2:50 — Full OS vision (labeled)

| Time | Visual | On-screen labels |
|---|---|---|
| 2:35–2:50 | Single slide, large label **VISION — NOT SHIPPED** | Changefeeds as scheduler · Multi-region · Shadow replay |

**Say:** “Research kernel ships today. Full OS is the roadmap—not in this binary.”

Do **not** show fake dashboards for unbuilt features.

---

## 2:50–2:55 — Close

| Time | Visual | Audio / caption |
|---|---|---|
| 2:50–2:55 | Title + tagline + repo/demo URL | “Kill the agent. The work does not die.” |

End hard before 3:00. Leave ~5s buffer if recording overruns.

---

## B-roll / cut list (if a take fails)

| Priority | Clip | Why |
|---|---|---|
| P0 | STORE→RETRIEVE→ACT under 0:25 | Contest timing |
| P0 | Kill + AS OF continuation | Core thesis |
| P0 | 23505 on screen | Invariant proof |
| P1 | MCP EXPLAIN + skill name | Featured tools |
| P1 | ccloud backup list JSON | Honest tooling |
| P2 | AWS diagram | Deployment |
| P2 | VISION card | Scope honesty |

---

## Captions checklist (burn in or YouTube CC)

- [ ] Phoenix  
- [ ] STORE / RETRIEVE / ACT  
- [ ] Distributed Vector Indexing — playbooks + episodes  
- [ ] KILL  
- [ ] AS OF SYSTEM TIME  
- [ ] SQLSTATE 23505  
- [ ] Managed MCP  
- [ ] Agent Skills (runtime)  
- [ ] ccloud backup list  
- [ ] AWS Lambda · S3 · EventBridge  
- [ ] VISION — NOT SHIPPED  

---

## Recording setup

- Resolution: 1080p, browser zoom so SQLSTATE and epoch are readable  
- Buttons on screen (exact labels): **SPAWN WORK**, **TICK**, **KILL**, **DOUBLE CLAIM**, **EXPLAIN**  
- Cursor highlights on KILL / DOUBLE CLAIM / EXPLAIN  
- Mute notifications; use seed `PHOENIX_SEED=42` for stable demo  
- Prefer one continuous take for 0:00–1:25; cutaways OK for terminal ccloud and AWS card  

---

## Audio script (tight, ~280 words)

> Phoenix. Kill the agent—the work does not die.  
> We store a refund as a CockroachDB work row.  
> On claim we retrieve playbooks and episodes from two vector indexes.  
> We act under a lease and epoch.  
> Kill the worker. The row stays.  
> A successor steals, bumps the epoch, reconstructs steps with AS OF SYSTEM TIME, and continues—no restart.  
> Two claimers: the loser gets SQLSTATE 23505.  
> The Auditor runs Agent Skills against Managed MCP—EXPLAIN and live queries.  
> ccloud lists managed backups; we stamp the id—we don’t fake backup create.  
> AWS: Lambda, S3, EventBridge. Memory is the kernel.  
> Full OS—changefeeds, multi-region, shadow replay—is vision, not shipped.  
> Phoenix.

Match pace to the timeline; drop sentences rather than rush past on-screen SQLSTATE.

# Phoenix — locked spec (option C)

**Product:** Phoenix — resurrection kernel for agents.
**Tagline:** Kill the agent. The work does not die.
**Contest:** CockroachDB × AWS Hackathon — Build with Agentic Memory. Deadline 2026-08-18 17:00 ET.
**Intensity:** Ship Research kernel. Narrate Full OS in README/architecture/video.

## One sentence
Workers are cattle. The work is a row. Death is a timestamp. Continuity is a CockroachDB transaction.

## Domain (demo)
Compensate a stuck checkout / refund. Not a chat UI. Not a PagerDuty clone.

## Invariants
1. At most one live owner per work item. Race loser: SQLSTATE **23505** (unique_violation), never claimed as 40001.
2. `epoch` increments on every steal. ACT with stale epoch is rejected.
3. Steps are idempotent: UNIQUE `(work_id, step_no)`.
4. Playbooks and open leases are **two access paths**. C-SPANN prefix columns are **equality / IN only**.
5. Resurrection = `AS OF SYSTEM TIME last_commit_ts` reconstruct + claim at now. Not restart.

## Featured tools (runtime, not Cursor)
- **Distributed Vector Indexing:** `playbooks(tenant_id, kind, embedding)` and `episodes(tenant_id, kind, embedding)`, cosine opclass.
- **Managed MCP:** Auditor Lambda, service-account bearer, `mcp-cluster-id`, `explain_query` / `get_table_schema` / `show_running_queries`. Read-only.
- **Agent Skills (runtime):** Auditor loads `triaging-live-sql-activity` or `cockroachdb-sql` and runs its inspection via MCP. `npx skills add` does not count.
- **ccloud (honest):** `cluster backup list -o json`, `cluster info -o json`. Stamp latest **managed** backup id. Weak SA `cluster create` → show **403**. No `cluster backup create` (does not exist).

## AWS
Lambda Function URLs + S3 + EventBridge 10s tick. Embeddings in-process (hash or MiniLM). No Bedrock.

## Demo URL
Required public form field (password gate OK) **and** hot URL + credentials in Additional Info.

## Video
Public YouTube, &lt; 3 min. STORE → RETRIEVE → ACT by 0:25. KILL. 23505. MCP EXPLAIN. AS OF pane.

## Official criterion names (Devpost)
Agentic Memory Design, Technological Implementation, Real-World Impact, Product Readiness, Creativity & Originality.

## Out of scope tonight
Changefeed-as-scheduler, Bedrock, ECS/ALB, LastLook/Aphelion/Orchestra code, fake ccloud verbs.

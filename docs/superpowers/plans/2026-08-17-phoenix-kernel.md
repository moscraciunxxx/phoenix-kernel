# Phoenix Kernel Implementation Plan

> **For agentic workers:** Parallel implementers own non-overlapping paths in CONTRACT.md. Orchestrator integrates.

**Goal:** Ship a Research resurrection kernel (option C): kill a worker, successor time-travels and continues; narrate Full OS in docs/video.

**Architecture:** CockroachDB is the kernel (works/steps/acts/playbooks/episodes/outbox). Lambdas are mortal. MemoryStore implements the same Store protocol for local demo. Auditor uses Managed MCP. ccloud only lists managed backups.

**Tech Stack:** Python 3.11+, FastAPI, psycopg3, vanilla web/, pytest. Optional CRDB when `PHOENIX_DATABASE_URL` is set.

## Global Constraints

- SQLSTATE 23505 on unique claim race; never call a unique abort 40001.
- C-SPANN prefixes: equality/IN only. Separate playbook and episode indexes. Leases are not vector-indexed.
- MCP is runtime Auditor (bearer + mcp-cluster-id), not Cursor.
- Skills count only if Auditor invokes them at runtime.
- No `ccloud cluster backup create`. Use `backup list` / `cluster info`. 403 on `cluster create`.
- No Bedrock. No LastLook/Aphelion/Orchestra code.
- Official criterion names on Devpost: Technological Implementation, Product Readiness.
- MIT LICENSE already present. Seed 42.
- Deadline 2026-08-18 17:00 ET.

See `/Volumes/Seagate/Coding Compete/projects/cockroachdb-ai-hackathon/phoenix/docs/SPEC.md` and `docs/CONTRACT.md`.

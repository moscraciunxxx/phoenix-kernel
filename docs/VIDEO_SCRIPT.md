# Phoenix — VoiceBank VO script (< 3:00)

Tied to [STORYBOARD.md](STORYBOARD.md). Spoken lines only. Burn-in captions stay on the picture; do not invent a YouTube URL here.

**Target:** 2:55 hard stop before 3:00. ~175 spoken words. Pause rather than rush past on-screen `SQLSTATE` / `AS OF`.  
**Voice:** VoiceBank only (`demo/generate_vo.py`). Never macOS `say` / Daniel.  
**YouTube title (when uploaded):** `Phoenix — Kill the agent. The work does not die. | CockroachDB × AWS`

Must-name tools (lower-thirds already in the storyboard): **VECTOR INDEX**, **Managed MCP**, **AS OF SYSTEM TIME**, **SQLSTATE 23505**, **Lambda / S3**.

---

## Timed VO

| Clock | On-screen (do not skip) | Speak |
|---|---|---|
| 0:00–0:08 | Title **Phoenix**. Work row `open`, no owner. | Agents die. The work should not. Memory is the kernel. CockroachDB holds the work. |
| 0:08–0:14 | **STORE** · new `works` row, kind=`refund` | We store durable work — not a chat session. |
| 0:14–0:20 | **RETRIEVE · VECTOR INDEX** playbooks + episodes | On claim we retrieve playbooks and episodes from two VECTOR INDEX paths. |
| 0:20–0:25 | **ACT · epoch fence** | We act under a lease and epoch. Steps are idempotent. |
| 0:25–0:45 | **KILL**. Owner cleared. Row still there. | Kill the agent. The process is cattle. The work row remains. |
| 0:45–1:05 | **STEAL · epoch++**. Split pane **AS OF SYSTEM TIME**. | A successor steals, bumps the epoch, reconstructs steps with AS OF SYSTEM TIME, and continues. Resurrection is not a restart. |
| 1:05–1:25 | **DOUBLE CLAIM**. Winner `ok`. Loser **SQLSTATE 23505**. Caption **Not 40001**. | Two claimers race. The loser gets SQLSTATE 23505. One live owner. The database enforces it. |
| 1:25–1:55 | **Auditor**. **Managed MCP** `explain_query`. Skill name. Live vs stub. | The Auditor runs Agent Skills against Managed MCP — EXPLAIN, schema, and live queries. Runtime, not Cursor. |
| 1:55–2:15 | **ccloud · backup list**. Flash **No backup create**. | ccloud lists managed backups. We stamp the id. We do not invent backup create. |
| 2:15–2:35 | **AWS Lambda · S3 · Function URL**. Outbox row. | Compute on Lambda. Artifacts on S3. Tick on the Function URL. Memory is the kernel. |
| 2:35–2:50 | **VISION — NOT SHIPPED** | Full OS — changefeeds, multi-region, shadow replay — is the roadmap, not in this binary. |
| 2:50–2:55 | Title + tagline. Repo / demo URL if they exist by record time. | Phoenix. Kill the agent. The work does not die. |

End hard. If a take overruns, drop the VISION sentence — never drop 23505 or AS OF.

---

## Concatenated VO (one take, for clone.py)

```
Agents die. The work should not. Memory is the kernel. CockroachDB holds the work.
We store durable work — not a chat session.
On claim we retrieve playbooks and episodes from two VECTOR INDEX paths.
We act under a lease and epoch. Steps are idempotent.
Kill the agent. The process is cattle. The work row remains.
A successor steals, bumps the epoch, reconstructs steps with AS OF SYSTEM TIME, and continues. Resurrection is not a restart.
Two claimers race. The loser gets SQLSTATE 23505. One live owner. The database enforces it.
The Auditor runs Agent Skills against Managed MCP — EXPLAIN, schema, and live queries. Runtime, not Cursor.
ccloud lists managed backups. We stamp the id. We do not invent backup create.
Compute on Lambda. Artifacts on S3. Tick on the Function URL. Memory is the kernel.
Full OS — changefeeds, multi-region, shadow replay — is the roadmap, not in this binary.
Phoenix. Kill the agent. The work does not die.
```

Word count: 175. At ~110–130 wpm that is ~1:20–1:35 of speech; leftover time is UI silence so judges can read rows.

---

## Sample renders (pipeline proof, not the YouTube file)

The Grok TUI concatenative take assembled unknown tokens (`phoenix` ← projects+having+orchestrator, `kill` ← know+into+library). That is why the wording did not match. The YouTube take uses Spark-TTS with `ref_text=None` (Horizon path) plus cloned word units in `VoiceBank/.../words/cloned/`.

```bash
# VoiceBank python — clone missing words, then 12 lines, stitch
"$HOME/VoiceBank/vitalie-cervinschi/.venv/bin/python" phoenix/demo/generate_vo.py
"$HOME/VoiceBank/vitalie-cervinschi/.venv/bin/python" phoenix/demo/compose_video.py
```

Do **not** call VoiceBank `clone_text()` (it leaks the Cedars memo transcript) or concatenative `render_text()` for the uploaded file.

Wavs are gitignored. Do not commit them.

---

## Record checklist

- [ ] Screen: 1080p, zoom so `23505` and epoch are readable  
- [ ] Captions: VECTOR INDEX, Managed MCP, AS OF SYSTEM TIME, SQLSTATE 23505, Lambda · S3 · EventBridge  
- [ ] Seed `PHOENIX_SEED=42` if the UI is live  
- [ ] Public or unlisted YouTube/Vimeo — paste the real URL into [DEVPOST_FORM.md](DEVPOST_FORM.md) only after upload  
- [ ] No invented video URL on the Devpost form  

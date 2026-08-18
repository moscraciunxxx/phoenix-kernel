const $ = (id) => document.getElementById(id);

const PHASE_ORDER = ["store", "retrieve", "act", "kill", "asof", "race", "explain"];

let selectedId = null;
let lastSnapshot = null;
const seenPhases = new Set();

async function api(path, method = "GET", body) {
  const opts = { method, headers: { "Content-Type": "application/json" } };
  if (body) opts.body = JSON.stringify(body);
  const res = await fetch(path, opts);
  const text = await res.text();
  let data;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { raw: text };
  }
  if (!res.ok) throw new Error(data.detail || data.error || res.statusText);
  return data;
}

function flash(kind, msg) {
  const el = $("banner");
  el.className = `banner ${kind}`;
  el.textContent = msg;
}

function hideBanner() {
  $("banner").className = "banner hidden";
}

function worksFrom(snap) {
  return snap && Array.isArray(snap.works) ? snap.works : [];
}

function workId(w) {
  return w.id || w.work_id;
}

function ownerName(w) {
  return w.owner_id || w.owner || "none";
}

function leaseLeft(iso) {
  if (!iso) return "—";
  const t = Date.parse(iso);
  if (Number.isNaN(t)) {
    const s = String(iso);
    return s.length >= 19 ? s.slice(11, 19) : s;
  }
  const sec = Math.round((t - Date.now()) / 1000);
  if (sec <= 0) return "expired";
  return `${sec}s`;
}

function markPhase(name) {
  if (name) seenPhases.add(name);
  document.querySelectorAll("[data-phase]").forEach((el) => {
    const p = el.getAttribute("data-phase");
    el.classList.toggle("done", seenPhases.has(p));
    el.classList.toggle("now", p === name);
  });
}

function inferPhases(snap) {
  if (worksFrom(snap).length) seenPhases.add("store");
  if (snap.last_retrieve) seenPhases.add("retrieve");
  const steps = snap.steps || [];
  if (steps.some((s) => s.status === "done") || snap.phase === "act") seenPhases.add("act");
  if (snap.phase === "kill" || (snap.log || []).some((e) => e.kind === "kill")) seenPhases.add("kill");
  if (snap.last_as_of) seenPhases.add("asof");
  const states = (snap.last_race && snap.last_race.sqlstates) || [];
  if (states.includes("23505")) seenPhases.add("race");
  if (snap.last_explain) seenPhases.add("explain");
  const last = [...PHASE_ORDER].reverse().find((p) => seenPhases.has(p));
  markPhase(last);
}

function selectedWork(snap) {
  const works = worksFrom(snap);
  return works.find((w) => workId(w) === selectedId) || works[0] || null;
}

function renderHud(snap) {
  const w = selectedWork(snap);
  $("hudEpoch").textContent = w ? String(w.epoch ?? 0) : "—";
  $("hudOwner").textContent = w ? ownerName(w) : "—";
  $("hudLease").textContent = w ? leaseLeft(w.lease_expires_at || w.lease) : "—";
  $("hudState").textContent = w ? w.state || "—" : "—";
  $("hudCommit").textContent = w && w.last_commit_ts ? String(w.last_commit_ts) : "—";
}

function renderWorks(snap) {
  const works = worksFrom(snap);
  const body = $("worksBody");
  if (!works.length) {
    body.innerHTML = `<tr><td colspan="8" class="empty">Core empty. SPAWN WORK to STORE a refund row.</td></tr>`;
    return;
  }
  if (!selectedId || !works.some((w) => workId(w) === selectedId)) {
    selectedId = workId(works[0]);
  }
  body.innerHTML = works
    .map((w) => {
      const id = workId(w);
      const dead = !w.owner_id && !w.owner && w.state !== "open" && w.state !== "done";
      const sel = id === selectedId ? "selected" : "";
      const lease = leaseLeft(w.lease_expires_at || w.lease);
      const short = (id || "").slice(0, 8);
      const checkout = w.checkout_id || (w.payload && w.payload.checkout_id) || "mission";
      return `<tr class="${sel}${dead ? " dead" : ""}" data-id="${id}">
        <td><input type="radio" name="work" ${id === selectedId ? "checked" : ""} /></td>
        <td>${short} · ${checkout}</td>
        <td>${w.kind || ""}</td>
        <td>${w.state || ""}</td>
        <td>${ownerName(w)}</td>
        <td>${w.epoch ?? 0}</td>
        <td>${lease}</td>
        <td>${w.next_step_name || w.next_step_label || w.next_step || "—"}</td>
      </tr>`;
    })
    .join("");
  body.querySelectorAll("tr[data-id]").forEach((row) => {
    row.addEventListener("click", () => {
      selectedId = row.getAttribute("data-id");
      renderWorks(lastSnapshot);
      renderHud(lastSnapshot);
    });
  });
}

function card(title, body) {
  return `<div class="card"><strong>${title}</strong><span>${body || ""}</span></div>`;
}

function renderRetrieve(data) {
  const play = $("playbookPane");
  const epi = $("episodePane");
  if (!data) {
    play.textContent = "Tick after spawn. Hits appear here.";
    epi.textContent = "Outcome memory for this tenant + kind.";
    return;
  }
  const books = data.playbooks || [];
  const episodes = data.episodes || [];
  const prefix = data.prefix
    ? `prefix tenant_id=${data.prefix.tenant_id} kind=${data.prefix.kind}`
    : "VECTOR INDEX (tenant_id, kind, embedding)";
  if (!books.length) {
    play.innerHTML = card("No playbook hits", prefix);
  } else {
    play.innerHTML = books
      .map((p) => {
        const score = p.score != null ? `score ${p.score}` : p.distance != null ? `dist ${p.distance}` : "";
        return card(p.title || p.id, `${score} · ${p.summary || p.body || ""}`);
      })
      .join("");
  }
  if (!episodes.length) {
    epi.innerHTML = card("No episode hits yet", prefix);
  } else {
    epi.innerHTML = episodes
      .map((e) => {
        const score = e.score != null ? `score ${e.score}` : e.distance != null ? `dist ${e.distance}` : "";
        const died = e.died_at ? `died ${String(e.died_at).slice(0, 19)}` : "episode";
        return card(e.summary || e.title || e.id, `${score} · ${died}`);
      })
      .join("");
  }
}

function renderAsOf(data) {
  const pane = $("asOfPane");
  if (!data) {
    pane.textContent = "KILL, then TICK. Successor continues — no restart.";
    return;
  }
  const steps = data.steps || data.as_of || [];
  const head = `epoch ${data.epoch ?? "?"} · ${data.label || "AS OF SYSTEM TIME last_commit_ts"}`;
  const ts = data.as_of_ts ? ` · ts ${data.as_of_ts}` : "";
  if (!steps.length) {
    pane.innerHTML = card(head + ts, "No committed breath yet. TICK once, then KILL, then TICK.");
    return;
  }
  pane.innerHTML =
    card(head + ts, "Reconstructed steps. Successor appends the next act — not step 1.") +
    steps
      .map((s) => card(`step ${s.step_no} · ${s.kind || s.name}`, s.status || "committed"))
      .join("");
}

function skillName(expl) {
  const skill = expl && expl.skill;
  if (!skill) return "";
  if (typeof skill === "string") return skill;
  return skill.name || "";
}

function renderExplain(expl) {
  if (!expl) {
    $("explainPane").textContent = "EXPLAIN — Managed MCP explain_query + skill triaging-live-sql-activity.";
    return;
  }
  const mcp = expl.mcp || {};
  const tools = mcp.tools || {};
  const eq = tools.explain_query || {};
  const sql = expl.sql || eq.sql || "";
  const plan = expl.plan || eq.plan || [];
  const planLines = Array.isArray(plan)
    ? plan.map((p) => (typeof p === "string" ? p : JSON.stringify(p))).join("\n")
    : JSON.stringify(plan, null, 2);
  const src = expl.source || (expl.stub ? "stub" : "auditor");
  const lines = [
    `source: ${src}`,
    `skill: ${skillName(expl) || "triaging-live-sql-activity"} (runtime)`,
    `tool: ${expl.tool || "explain_query"}`,
    expl.note ? `note: ${expl.note}` : "",
    sql ? `sql:\n${sql}` : "",
    planLines ? `plan:\n${planLines}` : "",
  ].filter(Boolean);
  $("explainPane").textContent = lines.join("\n\n");
}

function renderLog(snap) {
  const myth = {
    boot: "BOOT",
    store: "STORE",
    steal: "STEAL",
    retrieve: "RETRIEVE",
    act: "ACT",
    kill: "KILL",
    race: "23505",
    explain: "EXPLAIN",
    tick: "TICK",
    outbox: "OUTBOX",
  };
  const lines = (snap.log || []).slice(-20).map((e) => {
    const tag = myth[e.kind] || (e.kind || "").toUpperCase();
    return `${(e.ts || "").slice(11, 19)}  ${tag.padEnd(9)} ${e.msg || ""}`;
  });
  $("logPane").textContent = lines.join("\n") || "SPAWN WORK → TICK → KILL → TICK → DOUBLE CLAIM → EXPLAIN.";
}

function show23505(result) {
  const el = $("overlay23505");
  el.classList.remove("hidden");
  const claims = result.claims || [];
  const lines = claims.map((c) => {
    const mark = c.ok ? "WINNER" : "LOSER ";
    return `${mark}  ${c.worker_id}  ok=${c.ok}  sqlstate=${c.sqlstate || "—"}`;
  });
  $("overlayDetail").textContent = lines.join("\n") || "SQLSTATE 23505 unique_violation";
  markPhase("race");
}

function hide23505() {
  $("overlay23505").classList.add("hidden");
}

async function refresh() {
  const snap = await api("/api/snapshot");
  lastSnapshot = snap;
  const feat = snap.featured || {};
  const mode = snap.mode === "crdb" ? "CORE LIVE" : snap.mode || "stand-in";
  const mcp = (feat.managed_mcp && feat.managed_mcp.mode) || "";
  $("modeChip").textContent = mcp ? `${mode} · MCP ${mcp}` : mode;
  inferPhases(snap);
  renderWorks(snap);
  renderHud(snap);
  renderLog(snap);
  if (snap.last_retrieve) renderRetrieve(snap.last_retrieve);
  if (snap.last_as_of) renderAsOf(snap.last_as_of);
  if (snap.last_explain) renderExplain(snap.last_explain);
  const race = snap.last_race || {};
  const states = race.sqlstates || [];
  if (states.includes("23505") && !seenPhases.has("explain")) show23505(race);
}

async function spawn() {
  hideBanner();
  hide23505();
  await api("/api/work", "POST", { kind: "refund", payload: {} });
  markPhase("store");
  flash("store", "STORE — refund work row written to CockroachDB (or local stand-in)");
  await refresh();
}

async function tick() {
  hideBanner();
  hide23505();
  const result = await api("/api/tick", "POST");
  if (result.retrieve) {
    markPhase("retrieve");
    renderRetrieve(result.retrieve);
  }
  if (result.step) markPhase("act");
  if (result.resurrected) {
    markPhase("asof");
    flash("kill", "AS OF — successor reconstructed committed steps; epoch bumped");
    renderAsOf({
      steps: result.as_of,
      epoch: result.claimed && result.claimed.epoch,
      as_of_ts: result.claimed && result.claimed.last_commit_ts,
      label: "AS OF SYSTEM TIME last_commit_ts",
    });
  } else if (result.step) {
    flash("act", `ACT — step ${result.step.step_no} ${result.step.kind || ""} under lease + epoch`);
  } else if (result.retrieve) {
    flash("store", "RETRIEVE — playbooks + episodes vector hits");
  }
  await refresh();
}

async function kill() {
  if (!selectedId) {
    flash("kill", "Select a work row first.");
    return;
  }
  hide23505();
  await api(`/api/kill/${selectedId}`, "POST");
  markPhase("kill");
  flash("kill", "KILL — owner dropped, lease expired. The work row remains.");
  await refresh();
}

async function race() {
  if (!selectedId) {
    flash("race", "Select a work row first.");
    return;
  }
  const result = await api(`/api/double-claim/${selectedId}`, "POST");
  const states = result.sqlstates || (result.claims || []).map((c) => c.sqlstate);
  if ((states || []).includes("23505")) {
    show23505(result);
    flash("race", "SQLSTATE 23505 unique_violation");
  } else {
    hide23505();
    flash("race", "Clash resolved — " + JSON.stringify(states));
  }
  await refresh();
}

async function explain() {
  hide23505();
  const result = await api("/api/explain", "POST");
  markPhase("explain");
  renderExplain(result);
  flash("store", `EXPLAIN — source=${result.source || "auditor"} skill=${skillName(result) || "runtime"}`);
  await refresh();
}

function showErr(e) {
  flash("kill", e && e.message ? e.message : String(e));
}

async function phoenixSpawn() {
  try {
    await spawn();
  } catch (e) {
    showErr(e);
  }
}
async function phoenixTick() {
  try {
    await tick();
  } catch (e) {
    showErr(e);
  }
}
async function phoenixKill() {
  try {
    await kill();
  } catch (e) {
    showErr(e);
  }
}
async function phoenixRace() {
  try {
    await race();
  } catch (e) {
    showErr(e);
  }
}
async function phoenixExplain() {
  try {
    await explain();
  } catch (e) {
    showErr(e);
  }
}

$("btnSpawn").addEventListener("click", phoenixSpawn);
$("btnTick").addEventListener("click", phoenixTick);
$("btnKill").addEventListener("click", phoenixKill);
$("btnRace").addEventListener("click", phoenixRace);
$("btnExplain").addEventListener("click", phoenixExplain);
$("btnDismiss23505").addEventListener("click", hide23505);
$("overlay23505").addEventListener("click", (ev) => {
  if (ev.target === $("overlay23505")) hide23505();
});

window.phoenixSpawn = phoenixSpawn;
window.phoenixTick = phoenixTick;
window.phoenixKill = phoenixKill;
window.phoenixRace = phoenixRace;
window.phoenixExplain = phoenixExplain;

refresh().catch(showErr);
setInterval(() => refresh().catch(() => {}), 4000);

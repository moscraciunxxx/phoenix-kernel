"""Eight Phoenix invariants, measured on MemoryStore + isolated HTTP. No live CRDB."""

from __future__ import annotations

import json
import re
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from phoenix.api import create_app
from phoenix.auditor import Auditor
from phoenix.kernel import WorkerCycle
from phoenix.memory_store import MemoryStore
from phoenix.models import TENANT_DEMO, SQLSTATE_UNIQUE_VIOLATION, utcnow
from phoenix.worker import DemoRuntime

ROOT = Path(__file__).resolve().parents[1]
INIT_SQL = ROOT / "schema" / "001_init.sql"
BACKUP_CREATE = "ccloud cluster backup create"


def _isolated_client(monkeypatch):
    """Force DemoRuntime onto a fresh MemoryStore so dotenv CRDB leftovers cannot steal."""
    store = MemoryStore()
    runtime = DemoRuntime(store=store, mode="memory")
    monkeypatch.setattr("phoenix.api._runtime", runtime)
    return TestClient(create_app()), runtime, store


def test_inv_unique_live_owner_race_is_23505_never_40001() -> None:
    kernel = WorkerCycle(MemoryStore())
    work = kernel.create_work("refund", {"checkout_id": "chk_inv_race"})
    a, b = kernel.double_claim(work.id)
    winners = [r for r in (a, b) if r.ok]
    losers = [r for r in (a, b) if not r.ok]
    assert len(winners) == 1
    assert len(losers) == 1
    assert losers[0].sqlstate == SQLSTATE_UNIQUE_VIOLATION == "23505"
    assert losers[0].sqlstate != "40001"
    assert winners[0].sqlstate != "40001"


def test_inv_kill_successor_continues_next_step_and_epoch_bumps() -> None:
    store = MemoryStore()
    kernel = WorkerCycle(store)
    work = kernel.create_work("refund", {"checkout_id": "chk_inv_kill"})
    first = kernel.tick("worker_a")
    assert first.step is not None
    assert first.step.step_no == 0
    assert first.step.kind == "validate"
    assert first.resurrected is False
    epoch_1 = first.claim.work.epoch  # type: ignore[union-attr]

    kernel.kill(work.id)
    dead = store.get_work(work.id)
    assert dead is not None
    assert dead.owner_id is None

    second = kernel.tick("worker_b")
    assert second.step is not None
    assert second.step.step_no != 0
    assert second.step.step_no == 1
    assert second.step.kind == "refund"
    assert second.resurrected is True
    assert second.claim is not None and second.claim.work is not None
    assert second.claim.work.epoch == epoch_1 + 1


def test_inv_as_of_steps_reconstructs_committed_steps() -> None:
    store = MemoryStore()
    kernel = WorkerCycle(store)
    work = kernel.create_work("refund", {"checkout_id": "chk_inv_asof"})
    t0 = utcnow()
    first = kernel.tick("worker_a", now=t0)
    assert first.step is not None
    committed = store.as_of_steps(work.id, store.get_work(work.id).last_commit_ts)  # type: ignore[union-attr]
    assert [s.step_no for s in committed] == [0]
    assert committed[0].kind == "validate"
    assert committed[0].status == "done"
    assert store.as_of_steps(work.id, t0 - timedelta(seconds=1)) == []

    kernel.kill(work.id)
    second = kernel.tick("worker_b", now=t0 + timedelta(seconds=2))
    assert second.resurrected is True
    after = store.as_of_steps(work.id, store.get_work(work.id).last_commit_ts)  # type: ignore[union-attr]
    assert [s.step_no for s in after] == [0, 1]
    assert {s.kind for s in after} == {"validate", "refund"}
    pending = [s for s in store.get_steps(work.id) if s.status == "pending"]
    assert pending and pending[0].step_no == 2
    assert pending[0].step_no not in {s.step_no for s in after}


def test_inv_stale_epoch_rejected() -> None:
    store = MemoryStore()
    now = utcnow()
    work = store.create_work("refund", {"checkout_id": "chk_inv_stale"})
    r1 = store.claim(work.id, "worker_a", now)
    assert r1.ok and r1.work is not None
    stale = r1.work.epoch
    store.kill(work.id, now)
    r2 = store.claim(work.id, "worker_b", now + timedelta(seconds=1))
    assert r2.ok and r2.work is not None
    assert r2.work.epoch > stale
    assert store.reject_stale_act(work.id, stale) is True
    assert store.reject_stale_act(work.id, r2.work.epoch) is False


def test_inv_playbook_retrieve_equality_prefix() -> None:
    store = MemoryStore()
    hits = store.retrieve_playbooks(TENANT_DEMO, "refund", "refund stuck checkout")
    assert 1 <= len(hits) <= 3
    assert all(h.tenant_id == TENANT_DEMO and h.kind == "refund" for h in hits)
    assert store.retrieve_playbooks("t_other", "refund", "refund stuck checkout") == []
    assert store.retrieve_playbooks(TENANT_DEMO, "death", "refund stuck checkout") == []


def test_inv_explain_does_not_invent_backup_create() -> None:
    payload = Auditor().explain()
    blob = json.dumps(payload, default=str)
    lower = blob.lower()
    if BACKUP_CREATE in lower:
        assert "does not exist" in lower
    else:
        assert "ccloud cluster backup create" not in lower
    ccloud = payload.get("ccloud") if isinstance(payload, dict) else None
    if isinstance(ccloud, dict):
        note = json.dumps(ccloud, default=str).lower()
        assert "backup list" in note or "not created" in note or "not used" in note
        assert "cluster backup create" not in note or "does not exist" in note


def test_inv_http_spawn_tick_kill_tick_double_claim_explain(monkeypatch) -> None:
    client, _runtime, store = _isolated_client(monkeypatch)
    health = client.get("/health").json()
    assert health["ok"] is True
    assert health.get("store") == "memory"

    spawned = client.post("/api/work", json={"kind": "refund", "payload": {"checkout_id": "chk_inv_http"}}).json()
    assert spawned["ok"] is True
    work_id = spawned["work"]["id"]
    assert spawned["work"]["epoch"] == 0

    t1 = client.post("/api/tick").json()
    assert t1["ok"] is True
    assert t1.get("resurrected") is False
    step1 = t1.get("step") or {}
    assert step1.get("step_no") == 0
    assert step1.get("kind") == "validate"
    prefix = (t1.get("retrieve") or {}).get("prefix") or {}
    assert prefix.get("tenant_id") == TENANT_DEMO
    assert prefix.get("kind") == "refund"

    killed = client.post(f"/api/kill/{work_id}").json()
    assert killed.get("killed") is True
    after_kill = store.get_work(work_id)
    assert after_kill is not None
    assert after_kill.owner_id is None

    t2 = client.post("/api/tick").json()
    assert t2["ok"] is True
    assert t2.get("resurrected") is True
    step2 = t2.get("step") or {}
    assert step2.get("step_no") == 1
    assert step2.get("kind") == "refund"
    claimed = t2.get("claimed") or {}
    assert int(claimed.get("epoch") or 0) >= 2

    race = client.post(f"/api/double-claim/{work_id}").json()
    states = [str(s) for s in (race.get("sqlstates") or []) if s]
    assert "40001" not in states
    assert "23505" in states
    for claim in race.get("claims") or []:
        if not claim.get("ok"):
            assert claim.get("sqlstate") == "23505"

    expl = client.post("/api/explain").json()
    assert expl.get("ok") is True
    blob = str(expl).lower()
    assert BACKUP_CREATE not in blob or "does not exist" in blob

    snap = client.get("/api/snapshot").json()
    assert snap.get("mode") == "memory"
    assert any(w.get("id") == work_id for w in (snap.get("works") or []))


def test_inv_schema_comments_mention_23505_and_as_of() -> None:
    sql = INIT_SQL.read_text(encoding="utf-8")
    comments = "\n".join(line for line in sql.splitlines() if line.lstrip().startswith("--"))
    assert "23505" in comments
    assert "AS OF" in comments
    assert re.search(r"unique\s+race|race.*23505|23505.*unique", comments, re.I)
    assert "40001" in comments

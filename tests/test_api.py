from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from phoenix.api import create_app
from phoenix.kernel import WorkerCycle
from phoenix.memory_store import MemoryStore
from phoenix.models import utcnow
from phoenix.worker import DemoRuntime


def _isolated_client(monkeypatch):
    store = MemoryStore()
    runtime = DemoRuntime(store=store, mode="memory")
    monkeypatch.setattr("phoenix.api._runtime", runtime)
    return TestClient(create_app()), runtime


def test_demo_runtime_uses_kernel_cycle():
    rt = DemoRuntime(store=MemoryStore(), mode="memory")
    assert isinstance(rt.cycle, WorkerCycle)
    assert type(rt.cycle).__module__ == "phoenix.kernel"


def test_spawn_tick_kill_continue_and_23505(monkeypatch):
    client, _rt = _isolated_client(monkeypatch)
    assert client.get("/health").json()["ok"] is True

    spawned = client.post("/api/work", json={"kind": "refund", "payload": {}}).json()
    assert spawned["ok"] is True
    work_id = spawned["work"]["id"]

    t1 = client.post("/api/tick").json()
    assert t1["ok"] is True
    assert t1.get("resurrected") is False
    step1 = t1.get("step") or {}
    assert step1.get("step_no") == 0
    assert step1.get("kind") == "validate"
    retrieve = t1.get("retrieve") or {}
    assert retrieve.get("playbooks")
    assert retrieve.get("prefix", {}).get("kind") == "refund"

    killed = client.post(f"/api/kill/{work_id}").json()
    assert killed["killed"] is True

    t2 = client.post("/api/tick").json()
    assert t2["ok"] is True
    assert t2.get("resurrected") is True
    step2 = t2.get("step") or {}
    assert step2.get("step_no") != 0
    assert step2.get("step_no") == 1
    assert step2.get("kind") == "refund"
    claimed = t2.get("claimed") or {}
    assert int(claimed.get("epoch") or 0) >= 2

    race = client.post(f"/api/double-claim/{work_id}").json()
    states = [str(s) for s in (race.get("sqlstates") or []) if s]
    assert any(c.get("ok") for c in race.get("claims") or [])
    assert "23505" in states
    assert "40001" not in states
    snap = client.get("/api/snapshot").json()
    assert "23505" in [str(s) for s in (snap.get("last_race") or {}).get("sqlstates") or [] if s]

    expl = client.post("/api/explain").json()
    assert expl.get("ok") is True
    blob = str(expl).lower()
    assert "backup create" not in blob or "does not exist" in blob
    assert expl.get("ccloud") is not None
    assert "create" not in str(expl.get("ccloud", {})).lower() or "not used" in str(expl.get("ccloud", {})).lower() or "list" in str(expl.get("ccloud", {})).lower()


def test_api_spawn_tick_kill_tick_with_leftover_cluster_rows(monkeypatch):
    client, rt = _isolated_client(monkeypatch)
    now = utcnow()
    leftover_expired = rt.store.create_work("refund", {"checkout_id": "chk_cluster_expired"})
    rt.store.claim(leftover_expired.id, "senior-furseal-old", now - timedelta(seconds=60))
    leftover_unowned = rt.store.create_work("refund", {"checkout_id": "chk_cluster_unowned"})
    leftover_killed = rt.store.create_work("refund", {"checkout_id": "chk_cluster_killed"})
    rt.store.claim(leftover_killed.id, "old-owner", now - timedelta(seconds=50))
    rt.store.complete_step(leftover_killed.id, 0, {"ok": True}, now - timedelta(seconds=40))
    rt.store.kill(leftover_killed.id, now - timedelta(seconds=30))

    spawned = client.post("/api/work", json={"kind": "refund", "payload": {}}).json()
    work_id = spawned["work"]["id"]
    assert work_id not in {leftover_expired.id, leftover_unowned.id, leftover_killed.id}

    t1 = client.post("/api/tick").json()
    claimed1 = t1.get("claimed") or {}
    step1 = t1.get("step") or {}
    assert claimed1.get("id") == work_id
    assert step1.get("step_no") == 0
    assert step1.get("kind") == "validate"
    assert t1.get("resurrected") is False

    killed = client.post(f"/api/kill/{work_id}").json()
    assert killed["killed"] is True

    t2 = client.post("/api/tick").json()
    claimed2 = t2.get("claimed") or {}
    step2 = t2.get("step") or {}
    assert claimed2.get("id") == work_id
    assert step2.get("step_no") == 1
    assert step2.get("kind") == "refund"
    assert t2.get("resurrected") is True

    leftover = rt.store.get_work(leftover_expired.id)
    assert leftover is not None
    assert leftover.owner_id == "senior-furseal-old"


def test_static_ui_has_as_of_and_no_node_globals(monkeypatch):
    client, _rt = _isolated_client(monkeypatch)
    html = client.get("/").text
    js = client.get("/app.js").text
    css = client.get("/styles.css").text
    assert "PHOENIX — Kill the agent. The work does not die." in html
    for label in ("SPAWN WORK", "TICK", "KILL", "DOUBLE CLAIM", "EXPLAIN"):
        assert label in html
    assert "AS OF" in html
    assert "SQLSTATE 23505 unique_violation" in html
    assert 'id="overlay23505"' in html
    assert "<textarea" not in html.lower()
    assert "contenteditable" not in html.lower()
    assert "phoenixSpawn" in js
    assert "phoenixTick" in js
    assert "phoenixKill" in js
    assert "phoenixRace" in js
    assert "phoenixExplain" in js
    assert "SQLSTATE 23505 unique_violation" in js
    assert "require(" not in js
    assert "module.exports" not in js
    assert "process.env" not in js
    assert len(css) > 40
    web = Path(__file__).resolve().parents[1] / "web"
    assert (web / "index.html").is_file()
    assert (web / "app.js").is_file()
    assert (web / "styles.css").is_file()

    snap = client.get("/api/snapshot").json()
    assert "works" in snap
    assert "last_as_of" in snap
    assert "last_retrieve" in snap
    assert "last_explain" in snap

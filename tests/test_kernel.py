"""Kernel invariants: 23505, AS OF continuation, epoch fence, prefix retrieve, embed."""

from __future__ import annotations

import math
from datetime import timedelta

from phoenix.embed import DIM, embed
from phoenix.models import TENANT_DEMO, SQLSTATE_UNIQUE_VIOLATION, utcnow


def test_unique_claim_race_is_23505(kernel) -> None:
    work = kernel.create_work("refund", {"checkout_id": "chk_acme_1001", "reason": "stuck checkout"})
    a, b = kernel.double_claim(work.id)
    winners = [r for r in (a, b) if r.ok]
    losers = [r for r in (a, b) if not r.ok]
    assert len(winners) == 1
    assert len(losers) == 1
    assert losers[0].sqlstate == SQLSTATE_UNIQUE_VIOLATION
    assert losers[0].sqlstate == "23505"
    assert losers[0].sqlstate != "40001"


def test_kill_then_successor_continues_next_step(kernel, store) -> None:
    work = kernel.create_work("refund", {"checkout_id": "chk_acme_1004", "reason": "stuck checkout"})
    first = kernel.tick("worker_a")
    assert first.step is not None
    assert first.step.step_no == 0
    assert first.step.kind == "validate"
    assert first.resurrected is False

    kernel.kill(work.id)
    dead = store.get_work(work.id)
    assert dead is not None
    assert dead.owner_id is None
    assert dead.lease_expires_at is not None

    second = kernel.tick("worker_b")
    assert second.step is not None
    assert second.step.step_no != 0
    assert second.step.step_no == 1
    assert second.step.kind == "refund"
    assert second.resurrected is True
    assert second.claim is not None
    assert second.claim.work is not None
    assert second.claim.work.epoch > first.claim.work.epoch  # type: ignore[union-attr]

    steps = store.get_steps(work.id)
    assert steps[0].status == "done"
    assert steps[1].status == "done"
    assert steps[2].status == "pending"


def test_kill_continues_when_as_of_empty(kernel, store, monkeypatch) -> None:
    work = kernel.create_work("refund", {"checkout_id": "chk_acme_asof_empty"})
    first = kernel.tick("worker_a")
    assert first.step is not None and first.step.step_no == 0
    kernel.kill(work.id)
    monkeypatch.setattr(store, "as_of_steps", lambda *_a, **_k: [])
    second = kernel.tick("worker_b")
    assert second.resurrected is True
    assert second.step is not None
    assert second.step.step_no == 1
    assert second.step.kind == "refund"


def test_stale_epoch_rejected(kernel, store) -> None:
    work = kernel.create_work("refund", {"checkout_id": "chk_acme_1002"})
    now = utcnow()
    r1 = store.claim(work.id, "worker_a", now)
    assert r1.ok and r1.work is not None
    stale = r1.work.epoch
    kernel.kill(work.id)
    r2 = store.claim(work.id, "worker_b", now + timedelta(seconds=1))
    assert r2.ok and r2.work is not None
    assert r2.work.epoch > stale
    assert store.reject_stale_act(work.id, stale) is True
    assert store.reject_stale_act(work.id, r2.work.epoch) is False


def test_single_refund_script_is_kernel_names() -> None:
    from phoenix.models import REFUND_STEPS
    from phoenix.worker import REFUND_STEPS as WORKER_STEPS

    assert REFUND_STEPS == ("validate", "refund", "notify")
    assert [name for _no, name, _label in WORKER_STEPS] == list(REFUND_STEPS)
    assert [no for no, _name, _label in WORKER_STEPS] == [0, 1, 2]


def test_playbook_retrieve_equality_prefix(store) -> None:
    hits = store.retrieve_playbooks(TENANT_DEMO, "refund", "refund stuck checkout")
    assert len(hits) >= 1
    assert len(hits) <= 3
    assert all(h.tenant_id == TENANT_DEMO and h.kind == "refund" for h in hits)
    assert store.retrieve_playbooks("t_other", "refund", "refund stuck checkout") == []
    assert store.retrieve_playbooks(TENANT_DEMO, "death", "refund stuck checkout") == []


def test_episode_retrieve_equality_prefix(store) -> None:
    store.add_episode(TENANT_DEMO, "refund", None, "worker died mid-notify successor drained outbox")
    hits = store.retrieve_episodes(TENANT_DEMO, "refund", "died mid-notify")
    assert len(hits) >= 1
    assert all(h.tenant_id == TENANT_DEMO and h.kind == "refund" for h in hits)
    assert store.retrieve_episodes("t_other", "refund", "died mid-notify") == []
    assert store.retrieve_episodes(TENANT_DEMO, "death", "died mid-notify") == []


def test_steal_expired_takes_at_most_one_and_prefers_focus(store) -> None:
    now = utcnow()
    old_a = store.create_work("refund", {"checkout_id": "chk_leftover_a"})
    old_b = store.create_work("refund", {"checkout_id": "chk_leftover_b"})
    store.claim(old_a.id, "senior-furseal-a", now - timedelta(seconds=60))
    store.claim(old_b.id, "senior-furseal-b", now - timedelta(seconds=45))
    stolen = store.steal_expired("worker_b", now, preferred_work_id=old_b.id)
    assert len(stolen) == 1
    assert stolen[0].ok is True
    assert stolen[0].work is not None
    assert stolen[0].work.id == old_b.id
    leftover = store.get_work(old_a.id)
    assert leftover is not None
    assert leftover.owner_id == "senior-furseal-a"


def test_spawn_tick_kill_tick_ignores_leftover_expired_and_unowned(kernel, store) -> None:
    now = utcnow()
    leftover_expired = store.create_work("refund", {"checkout_id": "chk_leftover_expired"})
    store.claim(leftover_expired.id, "senior-furseal-old", now - timedelta(seconds=60))
    leftover_unowned = store.create_work("refund", {"checkout_id": "chk_leftover_unowned"})
    leftover_killed = store.create_work("refund", {"checkout_id": "chk_leftover_killed"})
    store.claim(leftover_killed.id, "old-owner", now - timedelta(seconds=50))
    store.complete_step(leftover_killed.id, 0, {"ok": True}, now - timedelta(seconds=40))
    store.kill(leftover_killed.id, now - timedelta(seconds=30))

    work = kernel.create_work("refund", {"checkout_id": "chk_focus_live"})
    first = kernel.tick("worker_a", now)
    assert first.work is not None
    assert first.work.id == work.id
    assert first.step is not None
    assert first.step.step_no == 0
    assert first.step.kind == "validate"
    assert first.resurrected is False

    kernel.kill(work.id, now)
    second = kernel.tick("worker_b", now)
    assert second.work is not None
    assert second.work.id == work.id
    assert second.step is not None
    assert second.step.step_no == 1
    assert second.step.kind == "refund"
    assert second.resurrected is True

    still_expired = store.get_work(leftover_expired.id)
    still_unowned = store.get_work(leftover_unowned.id)
    still_killed = store.get_work(leftover_killed.id)
    assert still_expired is not None and still_expired.owner_id == "senior-furseal-old"
    assert still_unowned is not None and still_unowned.owner_id is None
    assert still_killed is not None and still_killed.owner_id is None
    assert leftover_unowned.id != work.id


def test_embed_deterministic() -> None:
    a = embed("stuck checkout refund")
    b = embed("stuck checkout refund")
    c = embed("unrelated death memory")
    assert a == b
    assert a != c
    assert len(a) == DIM == 384
    assert all(-1.0 <= x <= 1.0 for x in a)
    assert abs(math.sqrt(sum(x * x for x in a)) - 1.0) < 1e-6

"""MemoryStore implements the Store protocol. No live CockroachDB."""

from __future__ import annotations

import inspect
import threading
from datetime import timedelta
from typing import get_protocol_members

from phoenix.memory_store import MemoryStore
from phoenix.models import (
    TENANT_DEMO,
    Act,
    OutboxItem,
    SQLSTATE_UNIQUE_VIOLATION,
    STEP_DONE,
    utcnow,
)
from phoenix.store import Store

PROTOCOL_METHODS = (
    "claim",
    "heartbeat",
    "steal_expired",
    "as_of_steps",
    "retrieve_playbooks",
    "retrieve_episodes",
    "append_act",
    "enqueue_outbox",
    "drain_outbox",
    "mark_outbox_sent",
    "reject_stale_act",
)


def test_store_protocol_member_set() -> None:
    assert get_protocol_members(Store) == set(PROTOCOL_METHODS)


def _param_names(fn) -> set[str]:
    return {name for name in inspect.signature(fn).parameters if name != "self"}


def test_memory_store_exposes_every_protocol_method() -> None:
    store = MemoryStore()
    for name in PROTOCOL_METHODS:
        fn = getattr(store, name, None)
        assert callable(fn), name
        proto = getattr(Store, name)
        assert _param_names(fn) >= _param_names(proto)


def test_crdb_store_class_declares_protocol_methods() -> None:
    from phoenix.crdb_store import CrdbStore

    for name in PROTOCOL_METHODS:
        assert callable(getattr(CrdbStore, name, None)), name


def test_claim_live_owner_race_is_unique_violation_not_serialization() -> None:
    store = MemoryStore()
    now = utcnow()
    work = store.create_work("refund", {"checkout_id": "chk_proto_race"})
    first = store.claim(work.id, "worker_a", now)
    second = store.claim(work.id, "worker_b", now)
    assert first.ok is True
    assert first.sqlstate is None
    assert first.work is not None
    assert first.work.owner_id == "worker_a"
    assert first.resurrected is False
    assert second.ok is False
    assert second.sqlstate == SQLSTATE_UNIQUE_VIOLATION == "23505"
    assert second.sqlstate != "40001"


def test_concurrent_claim_exactly_one_winner_23505() -> None:
    store = MemoryStore()
    now = utcnow()
    work = store.create_work("refund", {"checkout_id": "chk_proto_threads"})
    results: list = [None, None]
    barrier = threading.Barrier(2)

    def go(idx: int, worker: str) -> None:
        barrier.wait()
        results[idx] = store.claim(work.id, worker, now)

    threads = [
        threading.Thread(target=go, args=(0, "alpha")),
        threading.Thread(target=go, args=(1, "beta")),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    winners = [r for r in results if r is not None and r.ok]
    losers = [r for r in results if r is not None and not r.ok]
    assert len(winners) == 1
    assert len(losers) == 1
    assert losers[0].sqlstate == "23505"
    assert losers[0].sqlstate != "40001"


def test_heartbeat_epoch_fence_and_steal_expired() -> None:
    store = MemoryStore()
    now = utcnow()
    work = store.create_work("refund", {"checkout_id": "chk_proto_hb"})
    claimed = store.claim(work.id, "worker_a", now)
    assert claimed.ok and claimed.work is not None
    epoch = claimed.work.epoch
    assert store.heartbeat(work.id, "worker_a", epoch, now) is True
    assert store.heartbeat(work.id, "worker_a", epoch - 1, now) is False
    assert store.heartbeat(work.id, "worker_b", epoch, now) is False

    store.kill(work.id, now)
    assert store.heartbeat(work.id, "worker_a", epoch, now + timedelta(seconds=1)) is False
    stolen = store.steal_expired("worker_b", now + timedelta(seconds=1))
    assert len(stolen) == 1
    assert stolen[0].ok is True
    assert stolen[0].resurrected is True
    assert stolen[0].work is not None
    assert stolen[0].work.epoch == epoch + 1
    assert stolen[0].work.owner_id == "worker_b"


def test_as_of_steps_returns_only_committed_prefix() -> None:
    store = MemoryStore()
    t0 = utcnow()
    t1 = t0 + timedelta(seconds=2)
    t2 = t0 + timedelta(seconds=4)
    work = store.create_work("refund", {"checkout_id": "chk_proto_asof"})
    store.complete_step(work.id, 0, {"ok": True, "n": 0}, now=t0)
    store.complete_step(work.id, 1, {"ok": True, "n": 1}, now=t1)

    before = store.as_of_steps(work.id, t0 - timedelta(milliseconds=1))
    at_t0 = store.as_of_steps(work.id, t0)
    at_t1 = store.as_of_steps(work.id, t1)
    later = store.as_of_steps(work.id, t2)
    missing_ts = store.as_of_steps(work.id, None)
    other = store.as_of_steps("does-not-exist", t2)

    assert before == []
    assert missing_ts == []
    assert other == []
    assert [s.step_no for s in at_t0] == [0]
    assert [s.step_no for s in at_t1] == [0, 1]
    assert [s.step_no for s in later] == [0, 1]
    assert all(s.status == STEP_DONE for s in at_t1)
    assert all(s.committed_at is not None and s.committed_at <= t1 for s in at_t1)
    pending = [s for s in store.get_steps(work.id) if s.step_no == 2]
    assert pending and pending[0].status == "pending"
    assert 2 not in {s.step_no for s in later}


def test_retrieve_playbooks_and_episodes_use_equality_prefix() -> None:
    store = MemoryStore()
    playbooks = store.retrieve_playbooks(TENANT_DEMO, "refund", "refund stuck checkout", k=3)
    assert 1 <= len(playbooks) <= 3
    assert all(h.tenant_id == TENANT_DEMO and h.kind == "refund" for h in playbooks)
    assert store.retrieve_playbooks("t_other", "refund", "refund stuck checkout") == []
    assert store.retrieve_playbooks(TENANT_DEMO, "death", "refund stuck checkout") == []

    store.add_episode(TENANT_DEMO, "refund", None, "worker died mid-notify successor continued")
    store.add_episode("t_other", "refund", None, "other tenant death")
    store.add_episode(TENANT_DEMO, "death", None, "death kind episode")
    hits = store.retrieve_episodes(TENANT_DEMO, "refund", "died mid-notify", k=3)
    assert len(hits) >= 1
    assert all(h.tenant_id == TENANT_DEMO and h.kind == "refund" for h in hits)
    assert store.retrieve_episodes("t_other", "refund", "died mid-notify") == [] or all(
        h.tenant_id == "t_other" for h in store.retrieve_episodes("t_other", "refund", "died")
    )
    assert store.retrieve_episodes(TENANT_DEMO, "death", "died mid-notify") == [] or all(
        h.kind == "death" for h in store.retrieve_episodes(TENANT_DEMO, "death", "died")
    )


def test_stale_epoch_rejects_act_and_skips_append() -> None:
    store = MemoryStore()
    now = utcnow()
    work = store.create_work("refund", {"checkout_id": "chk_proto_epoch"})
    first = store.claim(work.id, "worker_a", now)
    assert first.ok and first.work is not None
    live_epoch = first.work.epoch
    store.append_act(
        Act(work_id=work.id, epoch=live_epoch, step_no=0, worker_id="worker_a", body={"n": 1})
    )
    assert len(store.list_acts(work.id)) == 1

    store.kill(work.id, now)
    second = store.claim(work.id, "worker_b", now + timedelta(seconds=1))
    assert second.ok and second.work is not None
    assert second.work.epoch > live_epoch
    assert store.reject_stale_act(work.id, live_epoch) is True
    assert store.reject_stale_act(work.id, second.work.epoch) is False

    store.append_act(
        Act(work_id=work.id, epoch=live_epoch, step_no=1, worker_id="worker_a", body={"stale": True})
    )
    store.append_act(
        Act(
            work_id=work.id,
            epoch=second.work.epoch,
            step_no=1,
            worker_id="worker_b",
            body={"fresh": True},
        )
    )
    bodies = [a.body for a in store.list_acts(work.id)]
    assert {"n": 1} in bodies
    assert {"fresh": True} in bodies
    assert {"stale": True} not in bodies


def test_outbox_enqueue_drain_mark_sent_is_idempotent() -> None:
    store = MemoryStore()
    work = store.create_work("refund", {"checkout_id": "chk_proto_outbox"})
    item = OutboxItem(
        id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        work_id=work.id,
        step_no=1,
        epoch=1,
        dest="ledger",
        payload={"action": "refund"},
    )
    store.enqueue_outbox(item)
    store.enqueue_outbox(item)
    first = store.drain_outbox(limit=10)
    assert [row.id for row in first] == [item.id]
    store.mark_outbox_sent(item.id)
    store.mark_outbox_sent(item.id)
    assert store.drain_outbox() == []
    sent = [row for row in store.list_outbox() if row.status == "sent"]
    assert len(sent) == 1

"""In-memory Store: 23505 claim races, epoch fencing, AS OF steps, dual retrieve."""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from phoenix.embed import embed
from phoenix.models import (
    TENANT_DEMO,
    Act,
    ClaimResult,
    EpisodeHit,
    OutboxItem,
    PlaybookHit,
    REFUND_STEPS,
    SQLSTATE_UNIQUE_VIOLATION,
    STEP_DONE,
    STEP_PENDING,
    Step,
    WORK_DONE,
    WORK_FAILED,
    WORK_OPEN,
    WORK_RUNNING,
    Work,
    utcnow,
)

LEASE_S = 15
GENESIS_HASH = "0" * 64

_SEED_PLAYBOOKS: tuple[tuple[str, str, str], ...] = (
    (
        "a1000000-0000-4000-8000-000000000001",
        "Authorize-then-void stuck checkout",
        "When checkout chk_acme_1001 is authorized but capture never lands, void the auth "
        "and append a refund-intent act. Validate, refund via ledger, notify.",
    ),
    (
        "a1000000-0000-4000-8000-000000000002",
        "Duplicate capture compensation",
        "Checkout chk_acme_1002 was captured twice. Issue one compensating refund for the "
        "duplicate capture amount via ledger and mark the extra capture step skipped.",
    ),
    (
        "a1000000-0000-4000-8000-000000000003",
        "Partial line-item refund",
        "Checkout chk_acme_1003 cancelled one captured line. Refund that line only on the "
        "ledger; leave tax and shipping as captured. Validate, refund, notify.",
    ),
)


@dataclass
class _Playbook:
    id: str
    tenant_id: str
    kind: str
    title: str
    body: str
    embedding: list[float]


@dataclass
class _Episode:
    id: str
    tenant_id: str
    kind: str
    work_id: str | None
    embedding: list[float]
    died_at: datetime | None = None


def _copy_work(work: Work) -> Work:
    return replace(
        work,
        payload=dict(work.payload),
        embedding=list(work.embedding) if work.embedding is not None else None,
    )


def _copy_step(step: Step) -> Step:
    return replace(
        step,
        input=dict(step.input),
        output=dict(step.output) if step.output is not None else None,
    )


def _copy_outbox(item: OutboxItem) -> OutboxItem:
    return replace(item, payload=dict(item.payload))


def _copy_act(act: Act) -> Act:
    return replace(act, body=dict(act.body))


def _cosine_distance(a: list[float], b: list[float]) -> float:
    n = min(len(a), len(b))
    if n == 0:
        return 1.0
    return 1.0 - sum(a[i] * b[i] for i in range(n))


def _act_hash(act: Act) -> str:
    raw = "|".join(
        (
            act.work_id,
            str(act.epoch),
            str(act.step_no),
            act.worker_id,
            act.prev_hash,
            json.dumps(act.body, sort_keys=True, default=str),
        )
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class MemoryStore:
    """Thread-safe KernelStore. One lock. Simulates unique_violation as 23505."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._works: dict[str, Work] = {}
        self._steps: dict[str, list[Step]] = {}
        self._acts: list[Act] = []
        self._outbox: dict[str, OutboxItem] = {}
        self._playbooks: list[_Playbook] = []
        self._episodes: list[_Episode] = []
        self._live_owners: dict[str, str] = {}
        self.last_as_of_source: str | None = None
        self._seed_playbooks()

    def _seed_playbooks(self) -> None:
        for pid, title, body in _SEED_PLAYBOOKS:
            text = f"{title} {body}"
            self._playbooks.append(
                _Playbook(
                    id=pid,
                    tenant_id=TENANT_DEMO,
                    kind="refund",
                    title=title,
                    body=body,
                    embedding=embed(text),
                )
            )

    def create_work(
        self,
        kind: str,
        payload: dict[str, Any],
        tenant_id: str = TENANT_DEMO,
        work_id: str | None = None,
        now: datetime | None = None,
    ) -> Work:
        now = now or utcnow()
        wid = work_id or str(uuid.uuid4())
        query = f"{kind} {json.dumps(payload, sort_keys=True, default=str)}"
        work = Work(
            id=wid,
            tenant_id=tenant_id,
            kind=kind,
            payload=dict(payload),
            state=WORK_OPEN,
            owner_id=None,
            epoch=0,
            created_at=now,
            embedding=embed(query),
        )
        steps = [
            Step(work_id=wid, step_no=i, kind=name, status=STEP_PENDING, input=dict(payload))
            for i, name in enumerate(REFUND_STEPS)
        ]
        with self._lock:
            if wid in self._works:
                raise ValueError(f"duplicate work_id {wid}")
            self._works[wid] = work
            self._steps[wid] = steps
            return _copy_work(work)

    def get_work(self, work_id: str) -> Work | None:
        with self._lock:
            work = self._works.get(work_id)
            return _copy_work(work) if work else None

    def list_works(self) -> list[Work]:
        with self._lock:
            return [_copy_work(w) for w in self._works.values()]

    def get_steps(self, work_id: str) -> list[Step]:
        with self._lock:
            return [_copy_step(s) for s in self._steps.get(work_id, ())]

    def list_acts(self, work_id: str | None = None) -> list[Act]:
        with self._lock:
            acts = self._acts if work_id is None else [a for a in self._acts if a.work_id == work_id]
            return [_copy_act(a) for a in acts]

    def list_outbox(self) -> list[OutboxItem]:
        with self._lock:
            return [_copy_outbox(o) for o in self._outbox.values()]

    def kill(self, work_id: str, now: datetime | None = None) -> None:
        now = now or utcnow()
        with self._lock:
            work = self._works.get(work_id)
            if work is None:
                return
            work.owner_id = None
            work.lease_expires_at = now
            self._live_owners.pop(work_id, None)

    def complete_step(
        self,
        work_id: str,
        step_no: int,
        output: dict[str, Any] | None,
        now: datetime | None = None,
    ) -> Step | None:
        now = now or utcnow()
        with self._lock:
            work = self._works.get(work_id)
            steps = self._steps.get(work_id)
            if work is None or steps is None:
                return None
            step = next((s for s in steps if s.step_no == step_no), None)
            if step is None:
                return None
            if step.status != STEP_DONE:
                step.status = STEP_DONE
                step.output = dict(output or {})
                step.committed_at = now
                work.last_commit_ts = now
            return _copy_step(step)

    def set_state(self, work_id: str, state: str) -> None:
        with self._lock:
            work = self._works.get(work_id)
            if work is None:
                return
            work.state = state
            if state in (WORK_DONE, WORK_FAILED):
                work.owner_id = None
                self._live_owners.pop(work_id, None)

    def add_episode(
        self,
        tenant_id: str,
        kind: str,
        work_id: str | None,
        text: str,
        died_at: datetime | None = None,
    ) -> None:
        with self._lock:
            self._episodes.append(
                _Episode(
                    id=str(uuid.uuid4()),
                    tenant_id=tenant_id,
                    kind=kind,
                    work_id=work_id,
                    embedding=embed(text),
                    died_at=died_at,
                )
            )

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "works": [
                    {
                        "id": w.id,
                        "tenant_id": w.tenant_id,
                        "kind": w.kind,
                        "payload": dict(w.payload),
                        "state": w.state,
                        "owner_id": w.owner_id,
                        "epoch": w.epoch,
                        "lease_expires_at": w.lease_expires_at,
                        "last_commit_ts": w.last_commit_ts,
                        "created_at": w.created_at,
                    }
                    for w in self._works.values()
                ],
                "steps": [
                    {
                        "work_id": s.work_id,
                        "step_no": s.step_no,
                        "kind": s.kind,
                        "status": s.status,
                        "input": dict(s.input),
                        "output": dict(s.output) if s.output is not None else None,
                        "committed_at": s.committed_at,
                    }
                    for steps in self._steps.values()
                    for s in steps
                ],
                "acts": [
                    {
                        "id": a.id,
                        "work_id": a.work_id,
                        "epoch": a.epoch,
                        "step_no": a.step_no,
                        "worker_id": a.worker_id,
                        "prev_hash": a.prev_hash,
                        "hash": a.hash,
                        "body": dict(a.body),
                        "created_at": a.created_at,
                    }
                    for a in self._acts
                ],
                "outbox": [
                    {
                        "id": o.id,
                        "work_id": o.work_id,
                        "step_no": o.step_no,
                        "epoch": o.epoch,
                        "dest": o.dest,
                        "payload": dict(o.payload),
                        "status": o.status,
                        "created_at": o.created_at,
                    }
                    for o in self._outbox.values()
                ],
            }

    def claim(self, work_id: str, worker_id: str, now, lease_s: int = LEASE_S) -> ClaimResult:
        with self._lock:
            return self._claim_unlocked(work_id, worker_id, now, lease_s)

    def heartbeat(
        self, work_id: str, worker_id: str, epoch: int, now, lease_s: int = LEASE_S
    ) -> bool:
        with self._lock:
            work = self._works.get(work_id)
            if work is None:
                return False
            if work.owner_id != worker_id or work.epoch != epoch:
                return False
            work.lease_expires_at = now + timedelta(seconds=lease_s)
            return True

    def steal_expired(
        self,
        worker_id: str,
        now,
        lease_s: int = LEASE_S,
        preferred_work_id: str | None = None,
    ) -> list[ClaimResult]:
        with self._lock:
            expired = [
                work
                for work in self._works.values()
                if work.state in (WORK_OPEN, WORK_RUNNING) and self._lease_expired(work, now)
            ]
            chosen = None
            if preferred_work_id:
                chosen = next((w for w in expired if w.id == preferred_work_id), None)
            if chosen is None and expired:
                expired.sort(key=lambda work: work.created_at, reverse=True)
                chosen = expired[0]
            if chosen is None:
                return []
            result = self._claim_unlocked(chosen.id, worker_id, now, lease_s)
            return [result] if result.ok else []

    def as_of_steps(self, work_id: str, ts) -> list[Step]:
        with self._lock:
            if ts is None:
                self.last_as_of_source = "fallback"
                return []
            out: list[Step] = []
            for step in self._steps.get(work_id, ()):
                if step.committed_at is not None and step.committed_at <= ts:
                    out.append(_copy_step(step))
            out.sort(key=lambda s: s.step_no)
            self.last_as_of_source = "as_of" if out else "fallback"
            return out

    def retrieve_playbooks(
        self, tenant_id: str, kind: str, query: str, k: int = 3
    ) -> list[PlaybookHit]:
        with self._lock:
            q = embed(query)
            ranked: list[PlaybookHit] = []
            for pb in self._playbooks:
                if pb.tenant_id != tenant_id or pb.kind != kind:
                    continue
                ranked.append(
                    PlaybookHit(
                        id=pb.id,
                        tenant_id=pb.tenant_id,
                        kind=pb.kind,
                        title=pb.title,
                        body=pb.body,
                        distance=_cosine_distance(q, pb.embedding),
                    )
                )
            ranked.sort(key=lambda h: (h.distance, h.id))
            return ranked[:k]

    def retrieve_episodes(
        self, tenant_id: str, kind: str, query: str, k: int = 3
    ) -> list[EpisodeHit]:
        with self._lock:
            q = embed(query)
            ranked: list[EpisodeHit] = []
            for ep in self._episodes:
                if ep.tenant_id != tenant_id or ep.kind != kind:
                    continue
                ranked.append(
                    EpisodeHit(
                        id=ep.id,
                        tenant_id=ep.tenant_id,
                        kind=ep.kind,
                        work_id=ep.work_id,
                        died_at=ep.died_at,
                        distance=_cosine_distance(q, ep.embedding),
                    )
                )
            ranked.sort(key=lambda h: (h.distance, h.id))
            return ranked[:k]

    def append_act(self, act: Act) -> None:
        with self._lock:
            if self._is_stale_unlocked(act.work_id, act.epoch):
                return
            if not act.id:
                act.id = str(uuid.uuid4())
            prev = GENESIS_HASH
            for existing in reversed(self._acts):
                if existing.work_id == act.work_id:
                    prev = existing.hash
                    break
            act.prev_hash = prev
            act.hash = _act_hash(act)
            self._acts.append(_copy_act(act))

    def enqueue_outbox(self, item: OutboxItem) -> None:
        with self._lock:
            if item.id in self._outbox:
                return
            for existing in self._outbox.values():
                if (
                    existing.work_id == item.work_id
                    and existing.step_no == item.step_no
                    and existing.epoch == item.epoch
                ):
                    return
            self._outbox[item.id] = _copy_outbox(item)

    def drain_outbox(self, limit: int = 10) -> list[OutboxItem]:
        with self._lock:
            pending = [o for o in self._outbox.values() if o.status == "pending"]
            pending.sort(key=lambda o: (o.created_at, o.id))
            return [_copy_outbox(o) for o in pending[:limit]]

    def mark_outbox_sent(self, id: str) -> None:
        with self._lock:
            item = self._outbox.get(id)
            if item is None:
                return
            item.status = "sent"

    def reject_stale_act(self, work_id: str, epoch: int) -> bool:
        with self._lock:
            return self._is_stale_unlocked(work_id, epoch)

    def _is_stale_unlocked(self, work_id: str, epoch: int) -> bool:
        work = self._works.get(work_id)
        if work is None:
            return True
        return epoch < work.epoch

    def _lease_live(self, work: Work, now: datetime) -> bool:
        return (
            work.owner_id is not None
            and work.lease_expires_at is not None
            and work.lease_expires_at > now
        )

    def _lease_expired(self, work: Work, now: datetime) -> bool:
        if work.lease_expires_at is None:
            return False
        return work.lease_expires_at <= now

    def _claim_unlocked(
        self, work_id: str, worker_id: str, now: datetime, lease_s: int
    ) -> ClaimResult:
        work = self._works.get(work_id)
        if work is None:
            return ClaimResult(ok=False)
        if work.state not in (WORK_OPEN, WORK_RUNNING):
            return ClaimResult(ok=False, work=_copy_work(work))
        live = self._lease_live(work, now)
        held = self._live_owners.get(work_id)
        if live and work.owner_id != worker_id:
            return ClaimResult(ok=False, sqlstate=SQLSTATE_UNIQUE_VIOLATION)
        if held is not None and held != worker_id and live:
            return ClaimResult(ok=False, sqlstate=SQLSTATE_UNIQUE_VIOLATION)
        if live and work.owner_id == worker_id:
            work.lease_expires_at = now + timedelta(seconds=lease_s)
            self._live_owners[work_id] = worker_id
            return ClaimResult(ok=True, work=_copy_work(work), resurrected=False, as_of=[])

        prev_owner = work.owner_id
        resurrected = (
            prev_owner is not None or work.epoch > 0 or work.last_commit_ts is not None
        )
        self._live_owners.pop(work_id, None)
        if work_id in self._live_owners:
            return ClaimResult(ok=False, sqlstate=SQLSTATE_UNIQUE_VIOLATION)
        self._live_owners[work_id] = worker_id
        work.owner_id = worker_id
        work.epoch += 1
        work.state = WORK_RUNNING
        work.lease_expires_at = now + timedelta(seconds=lease_s)
        as_of: list[Step] = []
        source = None
        if resurrected:
            ts = work.last_commit_ts
            if ts is not None:
                for step in self._steps.get(work.id, ()):
                    if step.committed_at is not None and step.committed_at <= ts:
                        as_of.append(_copy_step(step))
                as_of.sort(key=lambda s: s.step_no)
            source = "as_of" if as_of else "fallback"
            self.last_as_of_source = source
        return ClaimResult(
            ok=True,
            work=_copy_work(work),
            resurrected=resurrected,
            as_of=as_of,
            as_of_source=source,
        )

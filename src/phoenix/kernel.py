"""Worker cycle: claim → retrieve → one step → act → heartbeat. Kill / double-claim."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from phoenix.models import (
    TENANT_DEMO,
    Act,
    ClaimResult,
    EpisodeHit,
    OutboxItem,
    PlaybookHit,
    REFUND_STEPS,
    STEP_DONE,
    Step,
    WORK_DONE,
    Work,
    utcnow,
)
from phoenix.outbox import Outbox
from phoenix.store import KernelStore

LEASE_S = 15


@dataclass
class TickResult:
    work: Work | None = None
    claim: ClaimResult | None = None
    step: Step | None = None
    playbooks: list[PlaybookHit] = field(default_factory=list)
    episodes: list[EpisodeHit] = field(default_factory=list)
    resurrected: bool = False


class WorkerCycle:
    def __init__(self, store: KernelStore) -> None:
        self.store = store
        self.outbox = Outbox(store)
        self.last: TickResult | None = None
        self.focus_work_id: str | None = None

    def create_work(
        self,
        kind: str,
        payload: dict[str, Any],
        tenant_id: str = TENANT_DEMO,
    ) -> Work:
        work = self.store.create_work(kind, payload, tenant_id=tenant_id)
        self.focus_work_id = work.id
        return work

    def tick(self, worker_id: str, now: datetime | None = None) -> TickResult:
        now = now or utcnow()
        result = self._acquire(worker_id, now)
        if result is None or not result.ok or result.work is None:
            tick = TickResult(claim=result)
            self.last = tick
            return tick

        work = result.work
        query = _query_text(work)
        playbooks = self.store.retrieve_playbooks(work.tenant_id, work.kind, query, k=3)
        episodes = self.store.retrieve_episodes(work.tenant_id, work.kind, query, k=3)

        if result.resurrected:
            as_of = _successor_as_of(self.store, work, result)
            if not result.as_of:
                result.as_of = as_of
            done_nos = [s.step_no for s in as_of if s.status == STEP_DONE]
            next_no = (max(done_nos) + 1) if done_nos else 0
        else:
            next_no = _first_pending(self.store.get_steps(work.id))

        steps = {s.step_no: s for s in self.store.get_steps(work.id)}
        step = steps.get(next_no)
        if step is None:
            self.store.set_state(work.id, WORK_DONE)
            self.store.heartbeat(work.id, worker_id, work.epoch, now, LEASE_S)
            tick = TickResult(
                work=self.store.get_work(work.id),
                claim=result,
                playbooks=playbooks,
                episodes=episodes,
                resurrected=result.resurrected,
            )
            self.last = tick
            return tick

        output = self._execute_step(work, step, playbooks)
        committed = self.store.complete_step(work.id, step.step_no, output, now)
        act = Act(
            work_id=work.id,
            epoch=work.epoch,
            step_no=step.step_no,
            worker_id=worker_id,
            body={
                "step": step.kind,
                "output": output,
                "playbook_ids": [h.id for h in playbooks],
            },
            created_at=now,
        )
        if not self.store.reject_stale_act(work.id, work.epoch):
            self.store.append_act(act)
        self.store.heartbeat(work.id, worker_id, work.epoch, now, LEASE_S)

        remaining = [
            s for s in self.store.get_steps(work.id) if s.status != STEP_DONE and s.status != "skipped"
        ]
        if not remaining:
            self.store.set_state(work.id, WORK_DONE)
            self.store.add_episode(
                tenant_id=work.tenant_id,
                kind=work.kind,
                work_id=work.id,
                text=_query_text(work) + " completed",
            )

        tick = TickResult(
            work=self.store.get_work(work.id),
            claim=result,
            step=committed,
            playbooks=playbooks,
            episodes=episodes,
            resurrected=result.resurrected,
        )
        self.last = tick
        return tick

    def kill(self, work_id: str, now: datetime | None = None) -> None:
        self.store.kill(work_id, now or utcnow())
        self.focus_work_id = work_id

    def double_claim(
        self,
        work_id: str,
        worker_a: str = "worker_a",
        worker_b: str = "worker_b",
        now: datetime | None = None,
    ) -> tuple[ClaimResult, ClaimResult]:
        now = now or utcnow()
        a = self.store.claim(work_id, worker_a, now)
        b = self.store.claim(work_id, worker_b, now)
        return a, b

    def _acquire(self, worker_id: str, now: datetime) -> ClaimResult | None:
        # Spawned / killed work wins over leftover senior-furseal rows.
        # Newest unowned next. Steal at most one expired lease last.
        focused = self._claim_focus(worker_id, now)
        if focused is not None:
            return focused
        open_work = self._next_claimable()
        if open_work is not None:
            return self.store.claim(open_work.id, worker_id, now, LEASE_S)
        stolen = [
            r
            for r in self.store.steal_expired(
                worker_id, now, LEASE_S, preferred_work_id=self.focus_work_id
            )
            if r.ok
        ]
        if stolen:
            return stolen[0]
        return None

    def _claim_focus(self, worker_id: str, now: datetime) -> ClaimResult | None:
        if not self.focus_work_id:
            return None
        work = self.store.get_work(self.focus_work_id)
        if work is None or work.state not in ("open", "running"):
            return None
        expired = work.lease_expires_at is not None and work.lease_expires_at <= now
        if work.owner_id is None or expired:
            return self.store.claim(work.id, worker_id, now, LEASE_S)
        return None

    def _next_claimable(self) -> Work | None:
        candidates: list[Work] = []
        for work in self.store.list_works():
            if work.state not in ("open", "running"):
                continue
            if work.owner_id is None:
                candidates.append(work)
        if not candidates:
            return None
        candidates.sort(key=lambda w: w.created_at, reverse=True)
        return candidates[0]

    def _execute_step(
        self, work: Work, step: Step, playbooks: list[PlaybookHit]
    ) -> dict[str, Any]:
        if step.kind == "refund":
            item_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"phoenix:outbox:{work.id}:{step.step_no}"))
            self.store.enqueue_outbox(
                OutboxItem(
                    id=item_id,
                    work_id=work.id,
                    step_no=step.step_no,
                    epoch=work.epoch,
                    dest="ledger",
                    payload={
                        "action": "refund",
                        "work_id": work.id,
                        **dict(work.payload),
                    },
                )
            )
            return {"ok": True, "dest": "ledger", "outbox_id": item_id, "playbooks": len(playbooks)}
        if step.kind == "notify":
            return {"ok": True, "channel": "email"}
        return {"ok": True, "checked": list(work.payload.keys())}


def _successor_as_of(store: KernelStore, work: Work, claim: ClaimResult) -> list[Step]:
    """Reconstruct committed steps, then continue. Resurrection is not a restart.

    MemoryStore: committed_at <= last_commit_ts.
    CrdbStore: AS OF SYSTEM TIME last_commit_ts (inside store.as_of_steps).
    """
    as_of = list(claim.as_of or [])
    source = claim.as_of_source
    if not as_of:
        as_of = store.as_of_steps(work.id, work.last_commit_ts)
        source = getattr(store, "last_as_of_source", None) or "as_of"
    if not as_of:
        as_of = [s for s in store.get_steps(work.id) if s.status == STEP_DONE]
        source = "fallback"
    claim.as_of_source = source
    return as_of


def _query_text(work: Work) -> str:
    extra = json.dumps(work.payload, sort_keys=True, default=str)
    return f"{work.kind} {extra}"


def _first_pending(steps: list[Step]) -> int:
    pending = [s.step_no for s in steps if s.status != STEP_DONE and s.status != "skipped"]
    if pending:
        return min(pending)
    return len(REFUND_STEPS)

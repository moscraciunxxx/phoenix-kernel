"""Store protocol — CONTRACT.md kernel surface.

``Store`` is the CONTRACT surface. Do not add methods to it.
``KernelStore`` is the WorkerCycle binding: Store plus the helpers both
MemoryStore and CrdbStore implement so one tick path serves both backends.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from phoenix.models import (
    TENANT_DEMO,
    Act,
    ClaimResult,
    EpisodeHit,
    OutboxItem,
    PlaybookHit,
    Step,
    Work,
)


class Store(Protocol):
    def claim(self, work_id: str, worker_id: str, now, lease_s: int = 15) -> ClaimResult: ...

    def heartbeat(self, work_id: str, worker_id: str, epoch: int, now, lease_s: int = 15) -> bool: ...

    def steal_expired(
        self,
        worker_id: str,
        now,
        lease_s: int = 15,
        preferred_work_id: str | None = None,
    ) -> list[ClaimResult]: ...

    def as_of_steps(self, work_id: str, ts) -> list[Step]: ...

    def retrieve_playbooks(self, tenant_id: str, kind: str, query: str, k: int = 3) -> list[PlaybookHit]: ...

    def retrieve_episodes(self, tenant_id: str, kind: str, query: str, k: int = 3) -> list[EpisodeHit]: ...

    def append_act(self, act: Act) -> None: ...

    def enqueue_outbox(self, item: OutboxItem) -> None: ...

    def drain_outbox(self, limit: int = 10) -> list[OutboxItem]: ...

    def mark_outbox_sent(self, id: str) -> None: ...

    def reject_stale_act(self, work_id: str, epoch: int) -> bool: ...  # True if rejected


class KernelStore(Store, Protocol):
    """Store + helpers WorkerCycle actually calls. MemoryStore and CrdbStore both match."""

    def create_work(
        self,
        kind: str,
        payload: dict[str, Any],
        tenant_id: str = TENANT_DEMO,
        work_id: str | None = None,
        now: datetime | None = None,
    ) -> Work: ...

    def get_work(self, work_id: str) -> Work | None: ...

    def list_works(self) -> list[Work]: ...

    def get_steps(self, work_id: str) -> list[Step]: ...

    def complete_step(
        self,
        work_id: str,
        step_no: int,
        output: dict[str, Any] | None,
        now: datetime | None = None,
    ) -> Step | None: ...

    def set_state(self, work_id: str, state: str) -> None: ...

    def kill(self, work_id: str, now: datetime | None = None) -> None: ...

    def add_episode(
        self,
        tenant_id: str,
        kind: str,
        work_id: str | None,
        text: str,
        died_at: datetime | None = None,
    ) -> None: ...

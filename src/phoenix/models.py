"""Shared Phoenix kernel types. Aligns with schema/001_init.sql + CONTRACT.md."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


TENANT_DEMO = "t_acme"
KINDS = ("refund", "death")

# Work.state
WORK_OPEN = "open"
WORK_RUNNING = "running"
WORK_DONE = "done"
WORK_FAILED = "failed"
WORK_COMPENSATING = "compensating"

# Step.status
STEP_PENDING = "pending"
STEP_DONE = "done"
STEP_SKIPPED = "skipped"

# Outbox.status
OUTBOX_PENDING = "pending"
OUTBOX_SENT = "sent"
OUTBOX_FAILED = "failed"

SQLSTATE_UNIQUE_VIOLATION = "23505"

REFUND_STEPS = ("validate", "refund", "notify")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Work:
    id: str
    tenant_id: str
    kind: str
    payload: dict[str, Any] = field(default_factory=dict)
    state: str = WORK_OPEN
    owner_id: str | None = None
    epoch: int = 0
    lease_expires_at: datetime | None = None
    last_commit_ts: datetime | None = None
    created_at: datetime = field(default_factory=utcnow)
    embedding: list[float] | None = None

    @property
    def owner(self) -> str | None:
        return self.owner_id

    @owner.setter
    def owner(self, value: str | None) -> None:
        self.owner_id = value


@dataclass
class Step:
    work_id: str
    step_no: int
    kind: str
    status: str = STEP_PENDING
    input: dict[str, Any] = field(default_factory=dict)
    output: dict[str, Any] | None = None
    # MemoryStore stand-in for AS OF SYSTEM TIME (CRDB has no committed_at column).
    committed_at: datetime | None = None


@dataclass
class Act:
    work_id: str
    epoch: int
    step_no: int
    worker_id: str
    body: dict[str, Any] = field(default_factory=dict)
    id: str = ""
    prev_hash: str = ""
    hash: str = ""
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class PlaybookHit:
    id: str
    tenant_id: str
    kind: str
    title: str
    body: str
    distance: float


@dataclass
class EpisodeHit:
    id: str
    tenant_id: str
    kind: str
    work_id: str | None
    died_at: datetime | None
    distance: float


@dataclass
class OutboxItem:
    id: str
    work_id: str
    step_no: int
    epoch: int
    dest: str
    payload: dict[str, Any] = field(default_factory=dict)
    status: str = OUTBOX_PENDING
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class ClaimResult:
    ok: bool
    sqlstate: str | None = None
    work: Work | None = None
    resurrected: bool = False
    as_of: list[Step] = field(default_factory=list)
    as_of_source: str | None = None  # "as_of" | "fallback" | None

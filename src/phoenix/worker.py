"""Worker cycle: one tick = claim/steal + one step.

If KERNEL has not landed ``phoenix.memory_store.MemoryStore`` /
``phoenix.kernel.WorkerCycle``, this module supplies a local
``FallbackMemoryStore`` + ``DemoRuntime`` that honor CONTRACT invariants
(23505 on live-owner races, epoch bump on steal, idempotent steps, AS OF).
"""

from __future__ import annotations

import hashlib
import math
import os
import threading
import uuid
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Iterable


TENANT_DEMO = "t_acme"
KINDS = ("refund", "death")
LEASE_S = 15
EMBED_DIM = 384
SQLSTATE_UNIQUE = "23505"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _seed() -> int:
    raw = os.environ.get("PHOENIX_SEED", "42")
    try:
        return int(raw)
    except ValueError:
        return 42


def _iso(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return value


def jsonable(obj: Any) -> Any:
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, datetime):
        return _iso(obj)
    if is_dataclass(obj) and not isinstance(obj, type):
        return {k: jsonable(v) for k, v in asdict(obj).items()}
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, SimpleNamespace):
        return jsonable(vars(obj))
    if hasattr(obj, "__dict__") and not isinstance(obj, type):
        public = {k: v for k, v in vars(obj).items() if not k.startswith("_")}
        if public:
            return jsonable(public)
    return str(obj)


def hash_embed(text: str, dim: int = EMBED_DIM) -> list[float]:
    try:
        from phoenix.embed import embed as kernel_embed

        vec = kernel_embed(text)
        if vec:
            return list(vec)
    except Exception:
        pass
    seed = _seed()
    out: list[float] = []
    n = 0
    payload = text.encode("utf-8", errors="replace")
    while len(out) < dim:
        digest = hashlib.sha256(f"{seed}:{n}:".encode() + payload).digest()
        for byte in digest:
            out.append((byte / 255.0) * 2.0 - 1.0)
            if len(out) >= dim:
                break
        n += 1
    norm = math.sqrt(sum(x * x for x in out)) or 1.0
    return [x / norm for x in out]


def patterned_vec(offset: int, dim: int = EMBED_DIM) -> list[float]:
    return [((i + offset) % 16) / 15.0 for i in range(dim)]


def cosine(a: Iterable[float], b: Iterable[float]) -> float:
    aa = list(a)
    bb = list(b)
    n = min(len(aa), len(bb))
    if n == 0:
        return 0.0
    dot = sum(aa[i] * bb[i] for i in range(n))
    na = math.sqrt(sum(aa[i] * aa[i] for i in range(n)))
    nb = math.sqrt(sum(bb[i] * bb[i] for i in range(n)))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


try:
    from phoenix.models import (  # type: ignore
        TENANT_DEMO as _T,
        KINDS as _K,
        Act as _Act,
        ClaimResult as _ClaimResult,
        OutboxItem as _OutboxItem,
        Step as _Step,
        Work as _Work,
    )

    TENANT_DEMO = _T
    KINDS = tuple(_K)
    Work = _Work
    Step = _Step
    Act = _Act
    ClaimResult = _ClaimResult
    OutboxItem = _OutboxItem
    _KERNEL_MODELS = True
except Exception:
    _KERNEL_MODELS = False

    @dataclass
    class Work:
        id: str
        tenant_id: str
        kind: str
        payload: dict[str, Any] = field(default_factory=dict)
        state: str = "open"
        owner_id: str | None = None
        epoch: int = 0
        lease_expires_at: datetime | None = None
        last_commit_ts: datetime | None = None
        created_at: datetime = field(default_factory=utcnow)

        @property
        def owner(self) -> str | None:
            return self.owner_id

    @dataclass
    class Step:
        work_id: str
        step_no: int
        kind: str
        input: dict[str, Any] = field(default_factory=dict)
        output: dict[str, Any] | None = None
        status: str = "pending"
        committed_at: datetime | None = None

    @dataclass
    class Act:
        id: str
        work_id: str
        epoch: int
        step_no: int
        worker_id: str
        prev_hash: str
        hash: str
        body: dict[str, Any] = field(default_factory=dict)
        created_at: datetime = field(default_factory=utcnow)

    @dataclass
    class ClaimResult:
        ok: bool
        sqlstate: str | None
        work: Any
        resurrected: bool
        as_of: list[Any] = field(default_factory=list)

    @dataclass
    class OutboxItem:
        id: str
        work_id: str
        step_no: int
        epoch: int
        dest: str
        payload: dict[str, Any] = field(default_factory=dict)
        status: str = "pending"
        created_at: datetime = field(default_factory=utcnow)


@dataclass
class Playbook:
    id: str
    tenant_id: str
    kind: str
    title: str
    body: str
    embedding: list[float]


@dataclass
class Episode:
    id: str
    tenant_id: str
    kind: str
    work_id: str | None
    embedding: list[float]
    died_at: datetime | None = None
    summary: str = ""


@dataclass
class PlaybookHit:
    id: str
    tenant_id: str
    kind: str
    title: str
    body: str
    score: float


@dataclass
class EpisodeHit:
    id: str
    tenant_id: str
    kind: str
    work_id: str | None
    score: float
    died_at: datetime | None
    summary: str = ""


# Same script as phoenix.models.REFUND_STEPS (0-indexed). Kernel is the live owner.
_REFUND_LABELS = {
    "validate": "STORE validate checkout",
    "refund": "ACT ledger refund via outbox",
    "notify": "OUTBOX notify customer",
}
try:
    from phoenix.models import REFUND_STEPS as _KERNEL_REFUND_NAMES
except Exception:  # pragma: no cover - import-order fallback
    _KERNEL_REFUND_NAMES = ("validate", "refund", "notify")

REFUND_STEPS: list[tuple[int, str, str]] = [
    (i, name, _REFUND_LABELS.get(name, name))
    for i, name in enumerate(_KERNEL_REFUND_NAMES)
]

DEATH_STEPS: list[tuple[int, str, str]] = [
    (0, "record_death", "record worker death"),
    (1, "reconstruct_as_of", "AS OF last_commit_ts"),
    (2, "resume_next_step", "successor continues"),
]


def playbook_for(kind: str) -> list[tuple[int, str, str]]:
    if kind == "death":
        return DEATH_STEPS
    return REFUND_STEPS


def step_name(kind: str, step_no: int) -> str:
    for no, name, _label in playbook_for(kind):
        if no == step_no:
            return name
    return f"step_{step_no}"


def step_label(kind: str, step_no: int) -> str:
    for no, _name, label in playbook_for(kind):
        if no == step_no:
            return label
    return f"step {step_no}"


def next_step_no(work: Any, steps: list[Any]) -> int:
    done = [
        int(getattr(s, "step_no", 0) or 0)
        for s in steps
        if str(getattr(s, "work_id", "")) == str(_work_id(work))
        and getattr(s, "status", None) == "done"
    ]
    return (max(done) + 1) if done else 0


def _work_id(work: Any) -> str:
    return str(getattr(work, "id", None) or getattr(work, "work_id", "") or "")


def _owner_of(work: Any) -> str | None:
    val = getattr(work, "owner_id", None)
    if val is None:
        val = getattr(work, "owner", None)
    return val


def _set_owner(work: Any, owner: str | None) -> None:
    if hasattr(work, "owner_id"):
        work.owner_id = owner
    if hasattr(work, "owner") and not isinstance(getattr(type(work), "owner", None), property):
        work.owner = owner


def _lease_of(work: Any) -> datetime | None:
    return getattr(work, "lease_expires_at", None) or getattr(work, "lease_until", None)


def _set_lease(work: Any, when: datetime | None) -> None:
    if hasattr(work, "lease_expires_at"):
        work.lease_expires_at = when
    if hasattr(work, "lease_until"):
        work.lease_until = when


def lease_held(work: Any, now: datetime) -> bool:
    owner = _owner_of(work)
    lease = _lease_of(work)
    if not owner or lease is None:
        return False
    if lease.tzinfo is None:
        lease = lease.replace(tzinfo=timezone.utc)
    return lease > now


def _step_get(step: Any, key: str, default: Any = None) -> Any:
    if isinstance(step, dict):
        return step.get(key, default)
    return getattr(step, key, default)


def work_view(work: Any, steps: list[Any] | None = None) -> dict[str, Any]:
    steps = steps or []
    wid = _work_id(work)
    kind = getattr(work, "kind", None) or (work.get("kind") if isinstance(work, dict) else "refund")
    if isinstance(work, dict):
        payload = work.get("payload") or {}
        state = work.get("state", "open")
        owner = work.get("owner_id") or work.get("owner")
        epoch = int(work.get("epoch") or 0)
        lease = work.get("lease_expires_at") or work.get("lease_until")
        last_ts = work.get("last_commit_ts")
        created = work.get("created_at")
        tenant = work.get("tenant_id", TENANT_DEMO)
    else:
        payload = getattr(work, "payload", {}) or {}
        state = getattr(work, "state", "open")
        owner = _owner_of(work)
        epoch = int(getattr(work, "epoch", 0) or 0)
        lease = _lease_of(work)
        last_ts = getattr(work, "last_commit_ts", None)
        created = getattr(work, "created_at", None)
        tenant = getattr(work, "tenant_id", TENANT_DEMO)
    if not isinstance(payload, dict):
        payload = {"value": payload}
    own = [s for s in steps if str(_step_get(s, "work_id", "")) == str(wid)]
    pending = [
        s for s in own if _step_get(s, "status") not in ("done", "skipped")
    ]
    pending.sort(key=lambda s: int(_step_get(s, "step_no", 0) or 0))
    nxt = int(_step_get(pending[0], "step_no", 0) or 0) if pending else None
    nxt_name = _step_get(pending[0], "kind") if pending else None
    done_n = len([s for s in own if _step_get(s, "status") == "done"])
    closed = state == "done"
    return {
        "id": wid,
        "work_id": wid,
        "tenant_id": tenant,
        "kind": kind,
        "payload": payload,
        "state": state,
        "owner": owner,
        "owner_id": owner,
        "epoch": epoch,
        "lease_expires_at": _iso(lease),
        "lease_until": _iso(lease),
        "lease": _iso(lease),
        "last_commit_ts": _iso(last_ts),
        "created_at": _iso(created),
        "next_step": None if closed else nxt,
        "next_step_name": None if closed else nxt_name,
        "next_step_label": None if closed else nxt_name,
        "steps_done": done_n,
        "steps_total": len(own) or len(playbook_for(kind)),
        "checkout_id": payload.get("checkout_id") or payload.get("order_id"),
    }


def step_view(step: Any) -> dict[str, Any]:
    kind = _step_get(step, "kind", "")
    return {
        "work_id": str(_step_get(step, "work_id", "")),
        "step_no": int(_step_get(step, "step_no", 0) or 0),
        "kind": kind,
        "name": kind,
        "input": _step_get(step, "input", {}) or {},
        "output": _step_get(step, "output", None),
        "status": _step_get(step, "status", "pending"),
        "committed_at": _iso(_step_get(step, "committed_at", None)),
    }


def hit_view(hit: Any) -> dict[str, Any]:
    data = jsonable(hit) if not isinstance(hit, dict) else dict(hit)
    if "score" not in data:
        dist = data.get("distance")
        try:
            data["score"] = round(1.0 - float(dist), 4) if dist is not None else 0.0
        except (TypeError, ValueError):
            data["score"] = 0.0
    if not data.get("summary"):
        data["summary"] = data.get("title") or data.get("body") or data.get("id") or ""
    return data


def claim_view(result: Any) -> dict[str, Any]:
    work = getattr(result, "work", None)
    as_of = getattr(result, "as_of", None) or []
    return {
        "ok": bool(getattr(result, "ok", False)),
        "sqlstate": getattr(result, "sqlstate", None),
        "resurrected": bool(getattr(result, "resurrected", False)),
        "work": work_view(work) if work is not None else None,
        "as_of": [step_view(s) for s in as_of],
    }


class FallbackMemoryStore:
    """In-memory Store: UNIQUE live owner → 23505, steal bumps epoch, AS OF steps."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.works: dict[str, Work] = {}
        self.steps: list[Step] = []
        self._step_index: dict[tuple[str, int], Step] = {}
        self.acts: list[Act] = []
        self.outbox: list[OutboxItem] = []
        self.playbooks: list[Playbook] = []
        self.episodes: list[Episode] = []
        self.embeddings: dict[str, list[float]] = {}
        self._work_seq = 0
        self._ids = 0
        self._seed_catalog()

    def _new_id(self, prefix: str = "e") -> str:
        self._ids += 1
        return f"{prefix}{self._ids:08d}-{uuid.uuid4().hex[:4]}"

    def _new_work_id(self) -> str:
        self._work_seq += 1
        return f"00000000-0000-4000-8000-{self._work_seq:012d}"

    def _seed_catalog(self) -> None:
        seeds = [
            (
                "a1000000-0000-4000-8000-000000000001",
                "refund",
                "Authorize-then-void stuck checkout",
                "When checkout chk_acme_1001 is authorized but capture never lands, "
                "void the auth and append a refund-intent act.",
                0,
            ),
            (
                "a1000000-0000-4000-8000-000000000002",
                "refund",
                "Duplicate capture compensation",
                "Checkout chk_acme_1002 was captured twice. Issue one compensating refund.",
                3,
            ),
            (
                "a1000000-0000-4000-8000-000000000003",
                "refund",
                "Partial line-item refund",
                "Checkout chk_acme_1003 cancelled one captured line. Refund that line only.",
                7,
            ),
            (
                "a1000000-0000-4000-8000-000000000004",
                "refund",
                "Lease-death mid-refund",
                "If a worker dies mid-refund, the successor reconstructs completed steps "
                "via AS OF SYSTEM TIME and continues at the next step_no.",
                11,
            ),
            (
                "a1000000-0000-4000-8000-000000000005",
                "death",
                "Worker-death drill",
                "Record death, reconstruct AS OF last_commit_ts, resume. Never restart.",
                13,
            ),
        ]
        for pid, kind, title, body, off in seeds:
            self.playbooks.append(
                Playbook(
                    id=pid,
                    tenant_id=TENANT_DEMO,
                    kind=kind,
                    title=title,
                    body=body,
                    embedding=patterned_vec(off),
                )
            )
        now = utcnow()
        self.episodes.extend(
            [
                Episode(
                    id="c1000000-0000-4000-8000-000000000001",
                    tenant_id=TENANT_DEMO,
                    kind="refund",
                    work_id=None,
                    embedding=patterned_vec(1),
                    died_at=now - timedelta(hours=6),
                    summary="chk_acme_7711 card timeout after authorize; freeze then refund succeeded",
                ),
                Episode(
                    id="c1000000-0000-4000-8000-000000000002",
                    tenant_id=TENANT_DEMO,
                    kind="refund",
                    work_id=None,
                    embedding=patterned_vec(4),
                    died_at=now - timedelta(hours=3),
                    summary="chk_acme_3302 worker died mid-notify; successor drained outbox once",
                ),
                Episode(
                    id="c1000000-0000-4000-8000-000000000003",
                    tenant_id=TENANT_DEMO,
                    kind="death",
                    work_id=None,
                    embedding=patterned_vec(12),
                    died_at=now - timedelta(hours=1),
                    summary="lambda-07 lease expired; steal epoch++ ; AS OF reconstructed steps 1-2",
                ),
            ]
        )

    def create_work(
        self,
        kind: str = "refund",
        payload: dict[str, Any] | None = None,
        tenant_id: str = TENANT_DEMO,
        **_kwargs: Any,
    ) -> Work:
        payload = dict(payload or {})
        with self._lock:
            wid = self._new_work_id()
            work = Work(
                id=wid,
                tenant_id=tenant_id or TENANT_DEMO,
                kind=kind or "refund",
                payload=payload,
                state="open",
                owner_id=None,
                epoch=0,
                lease_expires_at=None,
                last_commit_ts=None,
                created_at=utcnow(),
            )
            self.works[wid] = work
            text = f"{work.kind} {payload}"
            self.embeddings[wid] = hash_embed(text)
            return work

    def get_work(self, work_id: str) -> Work | None:
        return self.works.get(work_id)

    def list_works(self) -> list[Work]:
        return list(self.works.values())

    def list_steps(self, work_id: str | None = None) -> list[Step]:
        if work_id is None:
            return list(self.steps)
        return [s for s in self.steps if s.work_id == work_id]

    def list_acts(self) -> list[Act]:
        return list(self.acts)

    def list_outbox(self) -> list[OutboxItem]:
        return list(self.outbox)

    def kill(self, work_id: str, now: datetime | None = None) -> Work | None:
        now = now or utcnow()
        with self._lock:
            work = self.works.get(work_id)
            if work is None:
                return None
            _set_owner(work, None)
            _set_lease(work, now - timedelta(milliseconds=1))
            if work.state == "open":
                work.state = "open"
            elif work.state not in ("done", "failed"):
                work.state = "running"
            return work

    def claim(
        self,
        work_id: str,
        worker_id: str,
        now: datetime,
        lease_s: int = LEASE_S,
    ) -> ClaimResult:
        with self._lock:
            work = self.works.get(work_id)
            if work is None:
                return ClaimResult(False, None, None, False, [])
            if work.state in ("done", "failed"):
                return ClaimResult(False, None, work, False, [])
            if lease_held(work, now) and _owner_of(work) != worker_id:
                return ClaimResult(False, SQLSTATE_UNIQUE, None, False, [])
            if lease_held(work, now) and _owner_of(work) == worker_id:
                _set_lease(work, now + timedelta(seconds=lease_s))
                return ClaimResult(True, None, work, False, [])
            steal = work.state != "open" or int(work.epoch or 0) > 0
            return self._take(work, worker_id, now, lease_s, steal=steal)

    def heartbeat(
        self,
        work_id: str,
        worker_id: str,
        epoch: int,
        now: datetime,
        lease_s: int = LEASE_S,
    ) -> bool:
        with self._lock:
            work = self.works.get(work_id)
            if work is None:
                return False
            if _owner_of(work) != worker_id or int(work.epoch or 0) != int(epoch):
                return False
            _set_lease(work, now + timedelta(seconds=lease_s))
            return True

    def steal_expired(
        self,
        worker_id: str,
        now: datetime,
        lease_s: int = LEASE_S,
    ) -> list[ClaimResult]:
        with self._lock:
            results: list[ClaimResult] = []
            for work in self.works.values():
                if work.state in ("done", "failed", "open"):
                    continue
                if lease_held(work, now):
                    continue
                results.append(self._take(work, worker_id, now, lease_s, steal=True))
            return results

    def _take(
        self,
        work: Work,
        worker_id: str,
        now: datetime,
        lease_s: int,
        steal: bool,
    ) -> ClaimResult:
        as_of: list[Step] = []
        resurrected = False
        if steal:
            work.epoch = int(work.epoch or 0) + 1
            resurrected = True
            if work.last_commit_ts is not None:
                as_of = self._as_of_unlocked(work.id, work.last_commit_ts)
        elif int(work.epoch or 0) == 0:
            work.epoch = 1
        _set_owner(work, worker_id)
        _set_lease(work, now + timedelta(seconds=lease_s))
        if work.state == "open":
            work.state = "running"
        return ClaimResult(True, None, work, resurrected, as_of)

    def as_of_steps(self, work_id: str, ts: datetime) -> list[Step]:
        with self._lock:
            return self._as_of_unlocked(work_id, ts)

    def _as_of_unlocked(self, work_id: str, ts: datetime) -> list[Step]:
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        out: list[Step] = []
        for step in self.steps:
            if step.work_id != work_id:
                continue
            when = step.committed_at
            if when is None:
                continue
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            if when <= ts:
                out.append(step)
        out.sort(key=lambda s: int(s.step_no))
        return out

    def retrieve_playbooks(
        self,
        tenant_id: str,
        kind: str,
        query: str,
        k: int = 3,
    ) -> list[PlaybookHit]:
        vec = hash_embed(query)
        scored: list[PlaybookHit] = []
        for pb in self.playbooks:
            if pb.tenant_id != tenant_id or pb.kind != kind:
                continue
            score = cosine(vec, pb.embedding)
            scored.append(
                PlaybookHit(
                    id=pb.id,
                    tenant_id=pb.tenant_id,
                    kind=pb.kind,
                    title=pb.title,
                    body=pb.body,
                    score=round(score, 4),
                )
            )
        scored.sort(key=lambda h: h.score, reverse=True)
        return scored[:k]

    def retrieve_episodes(
        self,
        tenant_id: str,
        kind: str,
        query: str,
        k: int = 3,
    ) -> list[EpisodeHit]:
        vec = hash_embed(query)
        scored: list[EpisodeHit] = []
        for ep in self.episodes:
            if ep.tenant_id != tenant_id or ep.kind != kind:
                continue
            score = cosine(vec, ep.embedding)
            scored.append(
                EpisodeHit(
                    id=ep.id,
                    tenant_id=ep.tenant_id,
                    kind=ep.kind,
                    work_id=ep.work_id,
                    score=round(score, 4),
                    died_at=ep.died_at,
                    summary=ep.summary,
                )
            )
        scored.sort(key=lambda h: h.score, reverse=True)
        return scored[:k]

    def append_step(self, step: Step) -> Step:
        with self._lock:
            key = (step.work_id, int(step.step_no))
            existing = self._step_index.get(key)
            if existing is not None:
                return existing
            self.steps.append(step)
            self._step_index[key] = step
            work = self.works.get(step.work_id)
            if work is not None and step.status == "done":
                work.last_commit_ts = step.committed_at or utcnow()
            return step

    def append_act(self, act: Act) -> None:
        with self._lock:
            if self._reject_stale_unlocked(act.work_id, act.epoch):
                return
            self.acts.append(act)

    def enqueue_outbox(self, item: OutboxItem) -> None:
        with self._lock:
            for existing in self.outbox:
                if (
                    existing.work_id == item.work_id
                    and existing.step_no == item.step_no
                    and existing.epoch == item.epoch
                ):
                    return
            self.outbox.append(item)

    def drain_outbox(self, limit: int = 10) -> list[OutboxItem]:
        with self._lock:
            pending = [o for o in self.outbox if o.status == "pending"]
            return pending[:limit]

    def mark_outbox_sent(self, id: str) -> None:
        with self._lock:
            for item in self.outbox:
                if item.id == id:
                    item.status = "sent"
                    return

    def reject_stale_act(self, work_id: str, epoch: int) -> bool:
        with self._lock:
            return self._reject_stale_unlocked(work_id, epoch)

    def _reject_stale_unlocked(self, work_id: str, epoch: int) -> bool:
        work = self.works.get(work_id)
        if work is None:
            return True
        return int(work.epoch or 0) != int(epoch)

    def last_act_hash(self, work_id: str) -> str:
        hashes = [a.hash for a in self.acts if a.work_id == work_id]
        return hashes[-1] if hashes else "0" * 64


def open_store() -> tuple[Any, str]:
    if os.environ.get("PHOENIX_FORCE_MEMORY") == "1":
        try:
            from phoenix.memory_store import MemoryStore as KernelMemoryStore

            return KernelMemoryStore(), "memory"
        except Exception:
            return FallbackMemoryStore(), "memory"
    url = os.environ.get("PHOENIX_DATABASE_URL")
    if url:
        try:
            from phoenix.crdb_store import CrdbStore

            return CrdbStore(url), "crdb"
        except Exception as exc:
            print(f"phoenix: CrdbStore failed, falling back to memory: {exc}")
    try:
        from phoenix.memory_store import MemoryStore as KernelMemoryStore

        inst = KernelMemoryStore()
        if all(hasattr(inst, name) for name in ("claim", "steal_expired", "create_work")):
            return inst, "memory"
    except Exception:
        pass
    return FallbackMemoryStore(), "memory"


try:
    from phoenix.kernel import WorkerCycle as KernelWorkerCycle  # type: ignore
except Exception:
    KernelWorkerCycle = None  # type: ignore[misc, assignment]


class WorkerCycle:
    """One tick = reaper steal or claim + exactly one step."""

    def __init__(self, store: Any, lease_s: int = LEASE_S) -> None:
        self.store = store
        self.lease_s = lease_s

    def tick(self, worker_id: str, now: datetime | None = None) -> dict[str, Any]:
        from phoenix.reaper import steal_expired

        now = now or utcnow()
        stolen = steal_expired(self.store, worker_id, now, lease_s=self.lease_s)
        claim: Any = stolen[0] if stolen else None
        picked: Any = None
        if claim is None:
            picked = self._pick_open()
            if picked is not None:
                claim = self.store.claim(_work_id(picked), worker_id, now, lease_s=self.lease_s)
        if claim is None or not getattr(claim, "ok", False):
            return {
                "worker_id": worker_id,
                "claimed": None,
                "step": None,
                "resurrected": False,
                "as_of": [],
                "sqlstate": getattr(claim, "sqlstate", None) if claim is not None else None,
                "retrieve": None,
            }
        work = claim.work
        retrieve = self._retrieve(work)
        step = self._advance_one_step(work, worker_id, now, retrieve)
        if hasattr(self.store, "heartbeat"):
            self.store.heartbeat(
                _work_id(work),
                worker_id,
                int(getattr(work, "epoch", 0) or 0),
                now,
                lease_s=self.lease_s,
            )
        drained = self._drain_one()
        return {
            "worker_id": worker_id,
            "claimed": work_view(work, self._all_steps()),
            "step": step_view(step) if step is not None else None,
            "resurrected": bool(getattr(claim, "resurrected", False)),
            "as_of": [step_view(s) for s in (getattr(claim, "as_of", None) or [])],
            "sqlstate": getattr(claim, "sqlstate", None),
            "retrieve": retrieve,
            "outbox_drained": drained,
        }

    def _pick_open(self) -> Any | None:
        works = _list_works(self.store)
        for work in works:
            if getattr(work, "state", None) == "open" and _owner_of(work) is None:
                return work
        return None

    def _all_steps(self) -> list[Any]:
        return _list_steps(self.store)

    def _retrieve(self, work: Any) -> dict[str, Any]:
        tenant = getattr(work, "tenant_id", TENANT_DEMO)
        kind = getattr(work, "kind", "refund")
        payload = getattr(work, "payload", {}) or {}
        query = f"{kind} stuck checkout refund {payload}"
        playbooks: list[Any] = []
        episodes: list[Any] = []
        if hasattr(self.store, "retrieve_playbooks"):
            try:
                playbooks = list(self.store.retrieve_playbooks(tenant, kind, query, k=3))
            except Exception:
                playbooks = []
        if hasattr(self.store, "retrieve_episodes"):
            try:
                episodes = list(self.store.retrieve_episodes(tenant, kind, query, k=3))
            except Exception:
                episodes = []
        return {
            "work_id": _work_id(work),
            "query": query,
            "index": "playbooks(tenant_id, kind, embedding) + episodes(tenant_id, kind, embedding)",
            "prefix": {"tenant_id": tenant, "kind": kind},
            "playbooks": jsonable(playbooks),
            "episodes": jsonable(episodes),
        }

    def _advance_one_step(
        self,
        work: Any,
        worker_id: str,
        now: datetime,
        retrieve: dict[str, Any],
    ) -> Step | None:
        wid = _work_id(work)
        kind = getattr(work, "kind", "refund")
        epoch = int(getattr(work, "epoch", 0) or 0)
        if hasattr(self.store, "reject_stale_act") and self.store.reject_stale_act(wid, epoch):
            return None
        script = playbook_for(kind)
        nxt = next_step_no(work, self._all_steps())
        match = next((row for row in script if row[0] == nxt), None)
        if match is None:
            work.state = "done"
            return None
        step_no, name, label = match
        output = self._execute(name, work, epoch, step_no, retrieve)
        step = Step(
            work_id=wid,
            step_no=step_no,
            kind=name,
            input={"label": label, "epoch": epoch},
            output=output,
            status="done",
            committed_at=now,
        )
        step = self._commit_step(step)
        prev = "0" * 64
        if hasattr(self.store, "last_act_hash"):
            prev = self.store.last_act_hash(wid)
        body = {"step": name, "label": label, "output": output}
        digest = hashlib.sha256(
            f"{prev}:{wid}:{step_no}:{epoch}:{name}".encode()
        ).hexdigest()
        act = Act(
            id=str(uuid.uuid4()),
            work_id=wid,
            epoch=epoch,
            step_no=step_no,
            worker_id=worker_id,
            prev_hash=prev,
            hash=digest,
            body=body,
            created_at=now,
        )
        if hasattr(self.store, "append_act"):
            self.store.append_act(act)
        if name == "close_work":
            work.state = "done"
        return step

    def _execute(
        self,
        name: str,
        work: Any,
        epoch: int,
        step_no: int,
        retrieve: dict[str, Any],
    ) -> dict[str, Any]:
        payload = getattr(work, "payload", {}) or {}
        checkout = payload.get("checkout_id") or payload.get("order_id")
        if name == "validate":
            return {"ok": True, "checked": list(payload.keys()), "retrieve": bool(retrieve)}
        if name == "refund":
            item = OutboxItem(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"phoenix:outbox:{_work_id(work)}:{step_no}")),
                work_id=_work_id(work),
                step_no=step_no,
                epoch=epoch,
                dest="ledger",
                payload={"action": "refund", "checkout_id": checkout, **dict(payload)},
                status="pending",
                created_at=utcnow(),
            )
            if hasattr(self.store, "enqueue_outbox"):
                self.store.enqueue_outbox(item)
            return {"ok": True, "dest": item.dest, "outbox_id": item.id, "refunded": True}
        if name == "notify":
            return {"ok": True, "channel": "email"}
        if name == "close_work":
            return {"state": "done"}
        if name == "record_death":
            return {"owner_was": _owner_of(work)}
        if name == "reconstruct_as_of":
            ts = getattr(work, "last_commit_ts", None)
            steps = []
            if ts is not None and hasattr(self.store, "as_of_steps"):
                steps = [step_view(s) for s in self.store.as_of_steps(_work_id(work), ts)]
            return {"as_of": _iso(ts), "steps": steps}
        if name == "resume_next_step":
            return {"resumed": True}
        return {"ok": True}

    def _commit_step(self, step: Step) -> Step:
        if hasattr(self.store, "append_step"):
            return self.store.append_step(step)
        steps = getattr(self.store, "steps", None)
        if isinstance(steps, list):
            steps.append(step)
        return step

    def _drain_one(self) -> dict[str, Any] | None:
        if not hasattr(self.store, "drain_outbox"):
            return None
        pending = self.store.drain_outbox(limit=1)
        if not pending:
            return None
        item = pending[0]
        oid = getattr(item, "id", None)
        if oid is not None and hasattr(self.store, "mark_outbox_sent"):
            self.store.mark_outbox_sent(oid)
        return jsonable(item)


def build_cycle(store: Any) -> Any:
    if KernelWorkerCycle is not None:
        try:
            return KernelWorkerCycle(store)
        except Exception:
            pass
    return WorkerCycle(store)


def _list_works(store: Any) -> list[Any]:
    if hasattr(store, "list_works"):
        return list(store.list_works())
    works = getattr(store, "works", None)
    if isinstance(works, dict):
        return list(works.values())
    if isinstance(works, list):
        return list(works)
    return []


def _list_steps(store: Any, work_id: str | None = None) -> list[Any]:
    if work_id and hasattr(store, "get_steps"):
        return list(store.get_steps(work_id))
    if hasattr(store, "list_works") and hasattr(store, "get_steps"):
        out: list[Any] = []
        for work in store.list_works():
            out.extend(store.get_steps(_work_id(work)))
        return out
    if hasattr(store, "list_steps"):
        return list(store.list_steps(work_id) if work_id else store.list_steps())
    if hasattr(store, "snapshot"):
        raw = store.snapshot().get("steps") or []
        if work_id is None:
            return list(raw)
        return [s for s in raw if str(_step_get(s, "work_id", "")) == str(work_id)]
    steps = getattr(store, "steps", None) or []
    if work_id is None:
        return list(steps)
    return [s for s in steps if str(_step_get(s, "work_id", "")) == work_id]


def _list_acts(store: Any) -> list[Any]:
    if hasattr(store, "list_acts"):
        return list(store.list_acts())
    return list(getattr(store, "acts", None) or [])


def _list_outbox(store: Any) -> list[Any]:
    if hasattr(store, "list_outbox"):
        return list(store.list_outbox())
    return list(getattr(store, "outbox", None) or [])


class DemoRuntime:
    """API-facing runtime: spawn, tick, kill, double-claim, snapshot."""

    def __init__(self, store: Any | None = None, mode: str | None = None) -> None:
        if store is None:
            store, detected = open_store()
            mode = mode or detected
        self.store = store
        self.mode = mode or "memory"
        self.cycle = build_cycle(store)
        self.lease_s = LEASE_S
        self.log: list[dict[str, Any]] = []
        self.last_explain: dict[str, Any] | None = None
        self.last_retrieve: dict[str, Any] | None = None
        self.last_as_of: dict[str, Any] | None = None
        self.last_race: dict[str, Any] | None = None
        self.phase = "idle"
        self._seq = 0
        self._checkout_n = 0
        self._lock = threading.Lock()
        if hasattr(self.store, "add_episode"):
            try:
                self.store.add_episode(
                    tenant_id=TENANT_DEMO,
                    kind="refund",
                    work_id=None,
                    text="chk_acme_3302 worker died mid-notify; successor drained outbox once",
                    died_at=utcnow(),
                )
            except Exception:
                pass
        self.emit("boot", f"store={self.mode} seed={_seed()}")

    def emit(self, kind: str, msg: str, **extra: Any) -> None:
        entry = {
            "ts": utcnow().isoformat(),
            "kind": kind,
            "msg": msg,
            **extra,
        }
        self.log.append(entry)
        if len(self.log) > 400:
            self.log = self.log[-400:]

    def next_worker_id(self) -> str:
        self._seq += 1
        return f"lambda-{self._seq:02d}"

    def create_work(self, kind: str = "refund", payload: dict[str, Any] | None = None) -> Any:
        payload = dict(payload or {})
        if "checkout_id" not in payload and "order_id" not in payload:
            self._checkout_n += 1
            payload["checkout_id"] = f"chk_acme_{1000 + self._checkout_n}"
        payload.setdefault("amount_cents", 4200)
        payload.setdefault("reason", "stuck_checkout")
        kind = kind or "refund"
        work = self.store.create_work(kind=kind, payload=payload, tenant_id=TENANT_DEMO)
        self.phase = "store"
        self.emit(
            "store",
            f"SPAWN {_work_id(work)} kind={kind} {payload.get('checkout_id')}",
            work_id=_work_id(work),
        )
        return work

    def _normalize_tick(self, raw: Any, worker_id: str) -> dict[str, Any]:
        if isinstance(raw, dict) and ("claimed" in raw or "worker_id" in raw):
            out = dict(raw)
            out.setdefault("worker_id", worker_id)
            if out.get("retrieve") and isinstance(out["retrieve"], dict):
                retrieve = dict(out["retrieve"])
                retrieve["playbooks"] = [hit_view(h) for h in (retrieve.get("playbooks") or [])]
                retrieve["episodes"] = [hit_view(h) for h in (retrieve.get("episodes") or [])]
                out["retrieve"] = retrieve
            return out
        work = getattr(raw, "work", None)
        claim = getattr(raw, "claim", None)
        step = getattr(raw, "step", None)
        playbooks = list(getattr(raw, "playbooks", None) or [])
        episodes = list(getattr(raw, "episodes", None) or [])
        as_of = list(getattr(claim, "as_of", None) or []) if claim is not None else []
        steps = _list_steps(self.store)
        retrieve = {
            "work_id": _work_id(work) if work is not None else None,
            "index": "playbooks(tenant_id, kind, embedding) + episodes(tenant_id, kind, embedding)",
            "prefix": {
                "tenant_id": getattr(work, "tenant_id", TENANT_DEMO) if work is not None else TENANT_DEMO,
                "kind": getattr(work, "kind", "refund") if work is not None else "refund",
            },
            "playbooks": [hit_view(h) for h in playbooks],
            "episodes": [hit_view(h) for h in episodes],
        }
        return {
            "worker_id": worker_id,
            "claimed": work_view(work, steps) if work is not None else None,
            "step": step_view(step) if step is not None else None,
            "resurrected": bool(getattr(raw, "resurrected", False)),
            "as_of": [step_view(s) for s in as_of],
            "sqlstate": getattr(claim, "sqlstate", None) if claim is not None else None,
            "retrieve": retrieve,
        }

    def _drain_outbox(self) -> dict[str, Any] | None:
        if not hasattr(self.store, "drain_outbox"):
            return None
        pending = self.store.drain_outbox(limit=1)
        if not pending:
            return None
        item = pending[0]
        oid = getattr(item, "id", None)
        if oid is not None and hasattr(self.store, "mark_outbox_sent"):
            self.store.mark_outbox_sent(oid)
        return jsonable(item)

    def tick(self, worker_id: str | None = None, now: datetime | None = None) -> dict[str, Any]:
        with self._lock:
            worker_id = worker_id or self.next_worker_id()
            now = now or utcnow()
            raw = self.cycle.tick(worker_id, now)
            result = self._normalize_tick(raw, worker_id)
            if result.get("outbox_drained") is None:
                result["outbox_drained"] = self._drain_outbox()
            claimed = result.get("claimed")
            if result.get("resurrected"):
                self.phase = "resurrect"
                as_of = result.get("as_of") or []
                wid = None
                if isinstance(claimed, dict):
                    wid = claimed.get("id") or claimed.get("work_id")
                self.last_as_of = {
                    "work_id": wid,
                    "as_of_ts": (claimed or {}).get("last_commit_ts") if isinstance(claimed, dict) else None,
                    "label": "AS OF SYSTEM TIME last_commit_ts",
                    "steps": as_of,
                    "epoch": (claimed or {}).get("epoch") if isinstance(claimed, dict) else None,
                }
                self.emit(
                    "steal",
                    f"STEAL {wid} {worker_id} epoch={self.last_as_of.get('epoch')} AS OF {len(as_of)} steps",
                    work_id=wid,
                )
            retrieve = result.get("retrieve")
            if retrieve:
                self.last_retrieve = retrieve
                n_pb = len(retrieve.get("playbooks") or [])
                n_ep = len(retrieve.get("episodes") or [])
                self.emit(
                    "retrieve",
                    f"RETRIEVE playbooks={n_pb} episodes={n_ep}",
                    work_id=retrieve.get("work_id"),
                )
                if self.phase != "resurrect":
                    self.phase = "retrieve"
            step = result.get("step")
            if step:
                if self.phase not in ("resurrect",):
                    self.phase = "act"
                self.emit(
                    "act",
                    f"ACT {step.get('work_id')} step={step.get('step_no')} {step.get('kind')}",
                    work_id=step.get("work_id"),
                )
            if claimed is None and step is None:
                self.emit("tick", f"TICK {worker_id} idle")
            drained = result.get("outbox_drained")
            if drained:
                self.emit("outbox", f"OUTBOX sent {drained.get('id') or drained.get('dest')}")
            result["phase"] = self.phase
            return result

    def kill(self, work_id: str, now: datetime | None = None) -> Any | None:
        now = now or utcnow()
        before = _get_work(self.store, work_id)
        if before is None:
            return None
        owner_was = _owner_of(before)
        if hasattr(self.store, "kill"):
            self.store.kill(work_id, now)
        else:
            _set_owner(before, None)
            _set_lease(before, now - timedelta(milliseconds=1))
        work = _get_work(self.store, work_id) or before
        self.phase = "kill"
        self.emit("kill", f"KILL {work_id} owner={owner_was} dropped — work row remains", work_id=work_id)
        return work

    def double_claim(self, work_id: str, now: datetime | None = None) -> dict[str, Any]:
        now = now or utcnow()
        work = _get_work(self.store, work_id)
        if work is None:
            return {"ok": False, "error": "not_found", "work_id": work_id}
        held = lease_held(work, now)
        incumbent = _owner_of(work) if held else "lambda-race-a"
        challenger = "lambda-race-b"
        a = self.store.claim(work_id, incumbent, now, lease_s=self.lease_s)
        b = self.store.claim(work_id, challenger, now, lease_s=self.lease_s)
        claims = [
            {
                "worker_id": incumbent,
                "ok": bool(getattr(a, "ok", False)),
                "sqlstate": getattr(a, "sqlstate", None),
                "resurrected": bool(getattr(a, "resurrected", False)),
            },
            {
                "worker_id": challenger,
                "ok": bool(getattr(b, "ok", False)),
                "sqlstate": getattr(b, "sqlstate", None),
                "resurrected": bool(getattr(b, "resurrected", False)),
            },
        ]
        sqlstates = [c["sqlstate"] for c in claims]
        self.last_race = {
            "work_id": work_id,
            "lease_held": held,
            "claims": claims,
            "sqlstates": sqlstates,
        }
        if SQLSTATE_UNIQUE in sqlstates:
            self.phase = "race"
            self.emit(
                "race",
                f"RACE {work_id} SQLSTATE 23505 unique_violation (not 40001)",
                work_id=work_id,
            )
        else:
            self.emit("race", f"RACE {work_id} sqlstates={sqlstates}", work_id=work_id)
        return {
            "ok": True,
            "work_id": work_id,
            "lease_held": held,
            "claims": claims,
            "sqlstates": sqlstates,
        }

    def snapshot(self) -> dict[str, Any]:
        works = _list_works(self.store)
        steps = _list_steps(self.store)
        local = self.mode != "crdb"
        return {
            "works": [work_view(w, steps) for w in works],
            "acts": jsonable(_list_acts(self.store)),
            "outbox": jsonable(_list_outbox(self.store)),
            "steps": [step_view(s) for s in steps],
            "last_explain": self.last_explain,
            "last_retrieve": self.last_retrieve,
            "last_as_of": self.last_as_of,
            "last_race": self.last_race,
            "log": list(self.log[-120:]),
            "phase": self.phase,
            "mode": self.mode,
            "featured": {
                "vector_index": {
                    "label": "CRDB VECTOR INDEX",
                    "mode": "local stand-in" if local else "live",
                },
                "managed_mcp": {
                    "label": "Managed MCP",
                    "mode": "local stand-in" if not os.environ.get("PHOENIX_MCP_TOKEN") else "live",
                },
                "aws": {
                    "label": "AWS Lambda/S3",
                    "mode": "local stand-in" if local else "lambda",
                },
            },
        }


def _get_work(store: Any, work_id: str) -> Any | None:
    if hasattr(store, "get_work"):
        return store.get_work(work_id)
    works = getattr(store, "works", None)
    if isinstance(works, dict):
        return works.get(work_id)
    for work in _list_works(store):
        if _work_id(work) == work_id:
            return work
    return None

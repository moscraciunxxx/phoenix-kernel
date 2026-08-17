"""Demo runtime: kernel WorkerCycle + MemoryStore / CrdbStore.

Kernel owns the tick path (claim → retrieve → one step → act). This module
is the API-facing wrapper: store selection, snapshot views, kill / race.
A thin FallbackMemoryStore alias remains if callers still import the name.
"""

from __future__ import annotations

import os
import threading
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

from phoenix.models import (
    TENANT_DEMO as _T,
    KINDS as _K,
    Act,
    ClaimResult,
    OutboxItem,
    SQLSTATE_UNIQUE_VIOLATION,
    Step,
    Work,
    utcnow as _model_utcnow,
)

TENANT_DEMO = _T
KINDS = tuple(_K)
LEASE_S = 15
EMBED_DIM = 384
SQLSTATE_UNIQUE = SQLSTATE_UNIQUE_VIOLATION

# Same refund script as models.REFUND_STEPS; numbered for UI / kernel-name tests.
REFUND_STEPS: list[tuple[int, str, str]] = [
    (0, "validate", "VALIDATE checkout payload"),
    (1, "refund", "ACT ledger refund"),
    (2, "notify", "NOTIFY customer"),
]


def utcnow() -> datetime:
    return _model_utcnow()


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


try:
    from phoenix.kernel import WorkerCycle as KernelWorkerCycle
except Exception:  # pragma: no cover — kernel landed; kept for import-order safety
    KernelWorkerCycle = None  # type: ignore[misc, assignment]


def _use_kernel() -> bool:
    return KernelWorkerCycle is not None


try:
    from phoenix.memory_store import MemoryStore as FallbackMemoryStore
except Exception:  # pragma: no cover
    FallbackMemoryStore = None  # type: ignore[misc, assignment]


def _force_memory() -> bool:
    return os.environ.get("PHOENIX_FORCE_MEMORY", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def open_store() -> tuple[Any, str]:
    url = os.environ.get("PHOENIX_DATABASE_URL")
    if url and not _force_memory():
        try:
            from phoenix.crdb_store import CrdbStore

            return CrdbStore(url), "crdb"
        except Exception as exc:
            print(f"phoenix: CrdbStore failed, falling back to memory: {exc}")
    if FallbackMemoryStore is not None:
        return FallbackMemoryStore(), "memory"
    from phoenix.memory_store import MemoryStore

    return MemoryStore(), "memory"


def build_cycle(store: Any) -> Any:
    if not _use_kernel():
        raise RuntimeError("phoenix.kernel.WorkerCycle is required")
    return KernelWorkerCycle(store)


WorkerCycle = KernelWorkerCycle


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
    pending = [s for s in own if _step_get(s, "status") not in ("done", "skipped")]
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
        "steps_total": len(own) or len(REFUND_STEPS),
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


class DemoRuntime:
    """API-facing runtime: spawn, tick, kill, double-claim, snapshot."""

    def __init__(self, store: Any | None = None, mode: str | None = None) -> None:
        if store is None:
            store, detected = open_store()
            mode = mode or detected
        self.store = store
        self.mode = mode or "memory"
        self._use_kernel = _use_kernel()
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
        self.emit("boot", f"store={self.mode} seed={os.environ.get('PHOENIX_SEED', '42')}")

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
        if hasattr(self.cycle, "create_work"):
            work = self.cycle.create_work(kind, payload, tenant_id=TENANT_DEMO)
        else:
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
        drain = getattr(getattr(self.cycle, "outbox", None), "drain", None)
        if callable(drain):
            pending = drain(limit=1)
        elif hasattr(self.store, "drain_outbox"):
            pending = self.store.drain_outbox(limit=1)
            if pending and hasattr(self.store, "mark_outbox_sent"):
                oid = getattr(pending[0], "id", None)
                if oid is not None:
                    self.store.mark_outbox_sent(oid)
        else:
            return None
        if not pending:
            return None
        return jsonable(pending[0])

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
        if hasattr(self.cycle, "kill"):
            self.cycle.kill(work_id, now)
        elif hasattr(self.store, "kill"):
            self.store.kill(work_id, now)
        else:
            _set_owner(before, None)
            _set_lease(before, now)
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
        owner = _owner_of(work)
        worker_a = owner if (held and owner) else "lambda-race-a"
        worker_b = "lambda-race-b"
        if hasattr(self.cycle, "double_claim"):
            a, b = self.cycle.double_claim(work_id, worker_a, worker_b, now)
        else:
            a = self.store.claim(work_id, worker_a, now, lease_s=self.lease_s)
            b = self.store.claim(work_id, worker_b, now, lease_s=self.lease_s)
        claims = [
            {
                "worker_id": worker_a,
                "ok": bool(getattr(a, "ok", False)),
                "sqlstate": getattr(a, "sqlstate", None),
                "resurrected": bool(getattr(a, "resurrected", False)),
            },
            {
                "worker_id": worker_b,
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

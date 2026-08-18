"""CockroachDB Store for senior-furseal. Activated when PHOENIX_DATABASE_URL is set."""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Json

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


def _vec(values: list[float]) -> str:
    return "[" + ",".join(f"{x:.8f}" for x in values) + "]"


def _parse_vec(raw: Any) -> list[float]:
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [float(x) for x in raw]
    text = str(raw).strip().lstrip("[").rstrip("]")
    if not text:
        return []
    return [float(p) for p in text.split(",")]


def _as_of_literal(ts: datetime) -> str:
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f+00")


def _work(row: dict[str, Any]) -> Work:
    payload = row.get("payload") or {}
    if isinstance(payload, str):
        payload = json.loads(payload)
    return Work(
        id=str(row["id"]),
        tenant_id=row["tenant_id"],
        kind=row["kind"],
        payload=dict(payload),
        state=row["state"],
        owner_id=row.get("owner_id"),
        epoch=int(row.get("epoch") or 0),
        lease_expires_at=row.get("lease_expires_at"),
        last_commit_ts=row.get("last_commit_ts"),
        created_at=row.get("created_at") or utcnow(),
    )


def _step(row: dict[str, Any]) -> Step:
    inp = row.get("input") or {}
    out = row.get("output")
    if isinstance(inp, str):
        inp = json.loads(inp)
    if isinstance(out, str):
        out = json.loads(out)
    return Step(
        work_id=str(row["work_id"]),
        step_no=int(row["step_no"]),
        kind=row["kind"],
        status=row["status"],
        input=dict(inp),
        output=dict(out) if isinstance(out, dict) else out,
        committed_at=row.get("committed_at"),
    )


class CrdbStore:
    """KernelStore on CockroachDB. Same claim/epoch/AS OF path as MemoryStore."""

    def __init__(self, dsn: str | None = None) -> None:
        self.dsn = dsn or os.environ["PHOENIX_DATABASE_URL"]
        self._conn = psycopg.connect(self.dsn, row_factory=dict_row, autocommit=True)
        self.last_as_of_source: str | None = None

    def close(self) -> None:
        self._conn.close()

    def _one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        with self._conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()

    def _all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._conn.cursor() as cur:
            cur.execute(sql, params)
            return list(cur.fetchall() or [])

    def _exec(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self._conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.rowcount or 0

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
        self._exec(
            """
            INSERT INTO tenants (id, name) VALUES (%s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (tenant_id, tenant_id),
        )
        self._exec(
            """
            INSERT INTO works (id, tenant_id, kind, payload, state, epoch, created_at)
            VALUES (%s, %s, %s, %s, %s, 0, %s)
            """,
            (wid, tenant_id, kind, Json(payload), WORK_OPEN, now),
        )
        for i, name in enumerate(REFUND_STEPS):
            self._exec(
                """
                INSERT INTO steps (work_id, step_no, kind, input, status)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (work_id, step_no) DO NOTHING
                """,
                (wid, i, name, Json(dict(payload)), STEP_PENDING),
            )
        row = self._one("SELECT * FROM works WHERE id = %s", (wid,))
        assert row is not None
        return _work(row)

    def get_work(self, work_id: str) -> Work | None:
        row = self._one("SELECT * FROM works WHERE id = %s", (work_id,))
        return _work(row) if row else None

    def list_works(self) -> list[Work]:
        return [_work(r) for r in self._all("SELECT * FROM works ORDER BY created_at")]

    def get_steps(self, work_id: str) -> list[Step]:
        return [
            _step(r)
            for r in self._all(
                "SELECT *, NULL::TIMESTAMPTZ AS committed_at FROM steps WHERE work_id = %s ORDER BY step_no",
                (work_id,),
            )
        ]

    def list_acts(self, work_id: str | None = None) -> list[Act]:
        rows = (
            self._all("SELECT * FROM acts WHERE work_id = %s ORDER BY created_at", (work_id,))
            if work_id
            else self._all("SELECT * FROM acts ORDER BY created_at")
        )
        out: list[Act] = []
        for r in rows:
            body = r.get("body") or {}
            if isinstance(body, str):
                body = json.loads(body)
            out.append(
                Act(
                    id=str(r["id"]),
                    work_id=str(r["work_id"]),
                    epoch=int(r["epoch"]),
                    step_no=int(r["step_no"]),
                    worker_id=r["worker_id"],
                    prev_hash=r.get("prev_hash") or "",
                    hash=r.get("hash") or "",
                    body=dict(body),
                    created_at=r.get("created_at") or utcnow(),
                )
            )
        return out

    def list_outbox(self) -> list[OutboxItem]:
        items: list[OutboxItem] = []
        for r in self._all("SELECT * FROM outbox ORDER BY created_at"):
            payload = r.get("payload") or {}
            if isinstance(payload, str):
                payload = json.loads(payload)
            items.append(
                OutboxItem(
                    id=str(r["id"]),
                    work_id=str(r["work_id"]),
                    step_no=int(r["step_no"]),
                    epoch=int(r["epoch"]),
                    dest=r["dest"],
                    payload=dict(payload),
                    status=r["status"],
                    created_at=r.get("created_at") or utcnow(),
                )
            )
        return items

    def kill(self, work_id: str, now: datetime | None = None) -> None:
        now = now or utcnow()
        self._exec("DELETE FROM live_owners WHERE work_id = %s", (work_id,))
        self._exec(
            "UPDATE works SET owner_id = NULL, lease_expires_at = %s WHERE id = %s",
            (now, work_id),
        )

    def complete_step(
        self,
        work_id: str,
        step_no: int,
        output: dict[str, Any] | None,
        now: datetime | None = None,
    ) -> Step | None:
        now = now or utcnow()
        n = self._exec(
            """
            UPDATE steps SET status = %s, output = %s
            WHERE work_id = %s AND step_no = %s AND status <> %s
            """,
            (STEP_DONE, Json(output or {}), work_id, step_no, STEP_DONE),
        )
        # Stamp after the step commit so AS OF last_commit_ts can see it.
        if n:
            self._exec(
                "UPDATE works SET last_commit_ts = clock_timestamp() WHERE id = %s",
                (work_id,),
            )
        rows = self.get_steps(work_id)
        return next((s for s in rows if s.step_no == step_no), None)

    def set_state(self, work_id: str, state: str) -> None:
        if state in (WORK_DONE, WORK_FAILED):
            self._exec("DELETE FROM live_owners WHERE work_id = %s", (work_id,))
            self._exec(
                "UPDATE works SET state = %s, owner_id = NULL WHERE id = %s",
                (state, work_id),
            )
        else:
            self._exec("UPDATE works SET state = %s WHERE id = %s", (state, work_id))

    def add_episode(
        self,
        tenant_id: str,
        kind: str,
        work_id: str | None,
        text: str,
        died_at: datetime | None = None,
    ) -> None:
        vec = _vec(embed(text))
        self._exec(
            """
            INSERT INTO episodes (tenant_id, kind, work_id, embedding, died_at)
            VALUES (%s, %s, %s, %s::VECTOR, %s)
            """,
            (tenant_id, kind, work_id, vec, died_at),
        )

    def snapshot(self) -> dict[str, Any]:
        return {
            "works": [
                {
                    "id": w.id,
                    "tenant_id": w.tenant_id,
                    "kind": w.kind,
                    "payload": w.payload,
                    "state": w.state,
                    "owner_id": w.owner_id,
                    "epoch": w.epoch,
                    "lease_expires_at": w.lease_expires_at,
                    "last_commit_ts": w.last_commit_ts,
                    "created_at": w.created_at,
                }
                for w in self.list_works()
            ],
            "steps": [
                {
                    "work_id": s.work_id,
                    "step_no": s.step_no,
                    "kind": s.kind,
                    "status": s.status,
                    "input": s.input,
                    "output": s.output,
                    "committed_at": s.committed_at,
                }
                for w in self.list_works()
                for s in self.get_steps(w.id)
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
                    "body": a.body,
                    "created_at": a.created_at,
                }
                for a in self.list_acts()
            ],
            "outbox": [
                {
                    "id": o.id,
                    "work_id": o.work_id,
                    "step_no": o.step_no,
                    "epoch": o.epoch,
                    "dest": o.dest,
                    "payload": o.payload,
                    "status": o.status,
                    "created_at": o.created_at,
                }
                for o in self.list_outbox()
            ],
        }

    def _load_claim(self, row: dict[str, Any], resurrected: bool) -> ClaimResult:
        work = _work(row)
        as_of: list[Step] = []
        source = None
        if resurrected and work.last_commit_ts is not None:
            as_of = self.as_of_steps(work.id, work.last_commit_ts)
            source = getattr(self, "last_as_of_source", None)
        return ClaimResult(
            ok=True,
            sqlstate=None,
            work=work,
            resurrected=resurrected,
            as_of=as_of,
            as_of_source=source,
        )

    def _sqlstate(self, exc: BaseException) -> str:
        return str(getattr(exc, "sqlstate", None) or "")

    def claim(self, work_id: str, worker_id: str, now, lease_s: int = LEASE_S) -> ClaimResult:
        now = now or utcnow()
        prior = self.get_work(work_id)
        if prior is None:
            return ClaimResult(ok=False, sqlstate=None)
        if prior.state not in (WORK_OPEN, WORK_RUNNING):
            return ClaimResult(ok=False, work=prior)
        live = (
            prior.owner_id is not None
            and prior.lease_expires_at is not None
            and prior.lease_expires_at > now
        )
        if live and prior.owner_id == worker_id:
            self.heartbeat(work_id, worker_id, prior.epoch, now, lease_s)
            return ClaimResult(
                ok=True,
                work=self.get_work(work_id) or prior,
                resurrected=False,
                as_of=[],
            )
        if live and prior.owner_id != worker_id:
            # Prove uniqueness with a real INSERT; loser is 23505, never 40001.
            try:
                with self._conn.transaction():
                    self._exec(
                        "INSERT INTO live_owners (work_id, worker_id, epoch) VALUES (%s, %s, %s)",
                        (work_id, worker_id, prior.epoch),
                    )
            except psycopg.Error as exc:
                state = self._sqlstate(exc)
                if state == "40001":
                    raise
                if state == SQLSTATE_UNIQUE_VIOLATION:
                    return ClaimResult(
                        ok=False,
                        sqlstate=SQLSTATE_UNIQUE_VIOLATION,
                        work=self.get_work(work_id) or prior,
                    )
                raise
            self._exec("DELETE FROM live_owners WHERE work_id = %s AND worker_id = %s", (work_id, worker_id))
            return ClaimResult(
                ok=False,
                sqlstate=SQLSTATE_UNIQUE_VIOLATION,
                work=self.get_work(work_id) or prior,
            )

        resurrected = bool(prior.owner_id or prior.epoch or prior.last_commit_ts)
        until = now + timedelta(seconds=lease_s)
        next_epoch = int(prior.epoch or 0) + 1
        try:
            with self._conn.transaction():
                locked = self._one("SELECT * FROM works WHERE id = %s FOR UPDATE", (work_id,))
                if locked is None:
                    return ClaimResult(ok=False)
                locked_work = _work(locked)
                if locked_work.state not in (WORK_OPEN, WORK_RUNNING):
                    return ClaimResult(ok=False, work=locked_work)
                still_live = (
                    locked_work.owner_id is not None
                    and locked_work.lease_expires_at is not None
                    and locked_work.lease_expires_at > now
                    and locked_work.owner_id != worker_id
                )
                if still_live:
                    self._exec(
                        "INSERT INTO live_owners (work_id, worker_id, epoch) VALUES (%s, %s, %s)",
                        (work_id, worker_id, locked_work.epoch),
                    )
                self._exec("DELETE FROM live_owners WHERE work_id = %s", (work_id,))
                self._exec(
                    "INSERT INTO live_owners (work_id, worker_id, epoch) VALUES (%s, %s, %s)",
                    (work_id, worker_id, next_epoch),
                )
                row = self._one(
                    """
                    UPDATE works
                       SET owner_id = %s,
                           epoch = %s,
                           state = %s,
                           lease_expires_at = %s
                     WHERE id = %s
                 RETURNING *
                    """,
                    (worker_id, next_epoch, WORK_RUNNING, until, work_id),
                )
        except psycopg.Error as exc:
            state = self._sqlstate(exc)
            if state == "40001":
                raise
            if state == SQLSTATE_UNIQUE_VIOLATION:
                return ClaimResult(
                    ok=False,
                    sqlstate=SQLSTATE_UNIQUE_VIOLATION,
                    work=self.get_work(work_id),
                )
            raise
        if row is None:
            return ClaimResult(ok=False, work=self.get_work(work_id))
        return self._load_claim(row, resurrected=resurrected)

    def heartbeat(
        self, work_id: str, worker_id: str, epoch: int, now, lease_s: int = LEASE_S
    ) -> bool:
        now = now or utcnow()
        n = self._exec(
            """
            UPDATE works
               SET lease_expires_at = %s
             WHERE id = %s AND owner_id = %s AND epoch = %s
            """,
            (now + timedelta(seconds=lease_s), work_id, worker_id, epoch),
        )
        return n == 1

    def steal_expired(
        self,
        worker_id: str,
        now,
        lease_s: int = LEASE_S,
        preferred_work_id: str | None = None,
    ) -> list[ClaimResult]:
        now = now or utcnow()
        rows = self._all(
            """
            SELECT id FROM works
             WHERE state IN (%s, %s)
               AND lease_expires_at IS NOT NULL
               AND lease_expires_at <= %s
             ORDER BY created_at DESC
            """,
            (WORK_OPEN, WORK_RUNNING, now),
        )
        ids = [str(row["id"]) for row in rows]
        if preferred_work_id and preferred_work_id in ids:
            target = preferred_work_id
        elif ids:
            target = ids[0]
        else:
            return []
        result = self.claim(target, worker_id, now, lease_s)
        return [result] if result.ok else []

    def as_of_steps(self, work_id: str, ts) -> list[Step]:
        if ts is None:
            return []
        if not isinstance(ts, datetime):
            ts = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        literal = _as_of_literal(ts)
        # AS OF SYSTEM TIME cannot take a placeholder — timestamp is a SQL constant.
        sql = (
            "SELECT *, NULL::TIMESTAMPTZ AS committed_at FROM steps "
            f"AS OF SYSTEM TIME '{literal}' "
            "WHERE work_id = %s AND status = %s ORDER BY step_no"
        )
        try:
            rows = self._all(sql, (work_id, STEP_DONE))
        except psycopg.Error:
            self.last_as_of_source = "fallback"
            return []
        self.last_as_of_source = "as_of"
        steps = [_step(r) for r in rows]
        for step in steps:
            if step.committed_at is None:
                step.committed_at = ts
        return steps

    def retrieve_playbooks(
        self, tenant_id: str, kind: str, query: str, k: int = 3
    ) -> list[PlaybookHit]:
        q = _vec(embed(query))
        rows = self._all(
            """
            SELECT id, tenant_id, kind, title, body,
                   embedding <=> %s::VECTOR AS distance
              FROM playbooks
             WHERE tenant_id = %s AND kind = %s
             ORDER BY embedding <=> %s::VECTOR
             LIMIT %s
            """,
            (q, tenant_id, kind, q, k),
        )
        return [
            PlaybookHit(
                id=str(r["id"]),
                tenant_id=r["tenant_id"],
                kind=r["kind"],
                title=r["title"],
                body=r["body"],
                distance=float(r["distance"] or 0),
            )
            for r in rows
        ]

    def retrieve_episodes(
        self, tenant_id: str, kind: str, query: str, k: int = 3
    ) -> list[EpisodeHit]:
        q = _vec(embed(query))
        rows = self._all(
            """
            SELECT id, tenant_id, kind, work_id, died_at,
                   embedding <=> %s::VECTOR AS distance
              FROM episodes
             WHERE tenant_id = %s AND kind = %s
             ORDER BY embedding <=> %s::VECTOR
             LIMIT %s
            """,
            (q, tenant_id, kind, q, k),
        )
        return [
            EpisodeHit(
                id=str(r["id"]),
                tenant_id=r["tenant_id"],
                kind=r["kind"],
                work_id=str(r["work_id"]) if r.get("work_id") else None,
                died_at=r.get("died_at"),
                distance=float(r["distance"] or 0),
            )
            for r in rows
        ]

    def append_act(self, act: Act) -> None:
        if self.reject_stale_act(act.work_id, act.epoch):
            return
        aid = act.id or str(uuid.uuid4())
        self._exec(
            """
            INSERT INTO acts (id, work_id, epoch, step_no, worker_id, prev_hash, hash, body)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                aid,
                act.work_id,
                act.epoch,
                act.step_no,
                act.worker_id,
                act.prev_hash or "0" * 64,
                act.hash or aid,
                Json(act.body),
            ),
        )

    def enqueue_outbox(self, item: OutboxItem) -> None:
        try:
            self._exec(
                """
                INSERT INTO outbox (id, work_id, step_no, epoch, dest, payload, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO NOTHING
                """,
                (
                    item.id or str(uuid.uuid4()),
                    item.work_id,
                    item.step_no,
                    item.epoch,
                    item.dest,
                    Json(item.payload),
                    item.status,
                ),
            )
        except psycopg.Error as exc:
            if getattr(exc, "sqlstate", None) == SQLSTATE_UNIQUE_VIOLATION:
                return
            raise

    def drain_outbox(self, limit: int = 10) -> list[OutboxItem]:
        rows = self._all(
            """
            SELECT * FROM outbox
             WHERE status = 'pending'
             ORDER BY created_at
             LIMIT %s
            """,
            (limit,),
        )
        items: list[OutboxItem] = []
        for r in rows:
            payload = r.get("payload") or {}
            if isinstance(payload, str):
                payload = json.loads(payload)
            items.append(
                OutboxItem(
                    id=str(r["id"]),
                    work_id=str(r["work_id"]),
                    step_no=int(r["step_no"]),
                    epoch=int(r["epoch"]),
                    dest=r["dest"],
                    payload=dict(payload),
                    status=r["status"],
                    created_at=r.get("created_at") or utcnow(),
                )
            )
        return items

    def mark_outbox_sent(self, id: str) -> None:
        self._exec("UPDATE outbox SET status = 'sent' WHERE id = %s", (id,))

    def reject_stale_act(self, work_id: str, epoch: int) -> bool:
        work = self.get_work(work_id)
        if work is None:
            return True
        return epoch < work.epoch

"""Reaper: steal expired leases so a successor can resurrect the work."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def steal_expired(
    store: Any,
    worker_id: str,
    now: datetime | None = None,
    lease_s: int = 15,
    preferred_work_id: str | None = None,
) -> list[Any]:
    """Wrap ``store.steal_expired`` with a UTC clock default."""
    if now is None:
        now = datetime.now(timezone.utc)
    return store.steal_expired(
        worker_id, now, lease_s=lease_s, preferred_work_id=preferred_work_id
    )

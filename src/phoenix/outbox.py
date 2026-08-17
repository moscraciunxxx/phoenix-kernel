"""Outbox drain: mark sent once; the same id is never delivered twice."""

from __future__ import annotations

from phoenix.models import OutboxItem
from phoenix.store import Store


class Outbox:
    def __init__(self, store: Store) -> None:
        self.store = store
        self._sent: set[str] = set()

    def drain(self, limit: int = 10) -> list[OutboxItem]:
        """Pull pending items and mark them sent. Same id never returned twice."""
        delivered: list[OutboxItem] = []
        for item in self.store.drain_outbox(max(limit, 1) * 2):
            if item.id in self._sent or item.status == "sent":
                continue
            self.store.mark_outbox_sent(item.id)
            self._sent.add(item.id)
            delivered.append(item)
            if len(delivered) >= limit:
                break
        return delivered

    def mark_sent(self, id: str) -> None:
        if id in self._sent:
            return
        self.store.mark_outbox_sent(id)
        self._sent.add(id)

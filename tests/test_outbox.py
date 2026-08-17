"""Outbox: drain marks sent; the same id is never delivered twice."""

from __future__ import annotations

from phoenix.models import OutboxItem
from phoenix.outbox import Outbox


def test_outbox_idempotent(store) -> None:
    item = OutboxItem(
        id="11111111-1111-4111-8111-111111111111",
        work_id="22222222-2222-4222-8222-222222222222",
        step_no=1,
        epoch=1,
        dest="ledger",
        payload={"action": "refund", "checkout_id": "chk_acme_1001"},
    )
    store.enqueue_outbox(item)
    store.enqueue_outbox(item)

    outbox = Outbox(store)
    first = outbox.drain()
    assert [row.id for row in first] == [item.id]
    assert store.list_outbox()[0].status == "sent"

    second = outbox.drain()
    assert second == []
    outbox.mark_sent(item.id)
    third = outbox.drain()
    assert third == []

    pending = [row for row in store.list_outbox() if row.status == "pending"]
    assert pending == []
    sent = [row for row in store.list_outbox() if row.status == "sent"]
    assert len(sent) == 1

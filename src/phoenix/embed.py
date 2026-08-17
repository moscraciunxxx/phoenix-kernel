"""Deterministic 384-d embeddings. Same text ⇒ same vector (PHOENIX_SEED)."""

from __future__ import annotations

import hashlib
import math
import os

DIM = 384
DEFAULT_SEED = 42


def _seed() -> int:
    raw = os.environ.get("PHOENIX_SEED", str(DEFAULT_SEED))
    try:
        return int(raw)
    except ValueError:
        return DEFAULT_SEED


def embed(text: str) -> list[float]:
    """SHA-256 chunk digest → 384 floats in [-1, 1], then L2-normalized."""
    seed = _seed()
    payload = (text or "").encode("utf-8")
    seed_bytes = seed.to_bytes(8, "big", signed=False)
    raw: list[float] = []
    n = 0
    while len(raw) < DIM:
        digest = hashlib.sha256(seed_bytes + payload + n.to_bytes(4, "big")).digest()
        for i in range(0, 32, 2):
            u = int.from_bytes(digest[i : i + 2], "big")
            raw.append((u / 32767.5) - 1.0)
            if len(raw) >= DIM:
                break
        n += 1
    norm = math.sqrt(sum(x * x for x in raw))
    if norm == 0.0:
        return raw
    return [x / norm for x in raw]

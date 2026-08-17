import os

os.environ["PHOENIX_SEED"] = "42"
os.environ["PHOENIX_FORCE_MEMORY"] = "1"
os.environ.pop("PHOENIX_DATABASE_URL", None)

import pytest

from phoenix.kernel import WorkerCycle
from phoenix.memory_store import MemoryStore


@pytest.fixture
def store() -> MemoryStore:
    return MemoryStore()


@pytest.fixture
def kernel(store: MemoryStore) -> WorkerCycle:
    return WorkerCycle(store)

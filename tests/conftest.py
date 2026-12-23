import os

import pytest

from benchmarks import r1
from benchmarks.redis_fixture import isolated_redis

r1.configure()


@pytest.fixture
def live_redis(monkeypatch):
    from app.core import cache

    binary = os.getenv("R1_REDIS_SERVER")
    if not binary:
        pytest.skip("Set R1_REDIS_SERVER to a redis-server executable")
    with isolated_redis(binary) as db:
        monkeypatch.setattr(cache, "redis_client", db)
        yield db

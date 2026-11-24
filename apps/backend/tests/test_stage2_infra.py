"""Stage 2 coverage: job queue unit paths, worker entry point, goal guards."""

import asyncio
import os
import re

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.models import Base
from app.jobs.queue import (
    QueueHealthCheck,
    QueueUnavailableError,
    RedisJobQueue,
    UnavailableJobQueue,
)

REDIS_URL = os.environ.get("UGA_REDIS_URL")
REDIS1 = re.sub(r"/0(\?.*)?$", "/1", REDIS_URL) if REDIS_URL else None


class _FailingRedis:
    async def lpush(self, *a, **k):
        from redis.exceptions import RedisError
        raise RedisError("boom")

    async def llen(self, *a, **k):
        from redis.exceptions import RedisError
        raise RedisError("boom")

    async def brpop(self, *a, **k):
        from redis.exceptions import RedisError
        raise RedisError("boom")


class TestQueueFailurePaths:
    def test_push_redis_error_raises_unavailable(self):
        q = RedisJobQueue(_FailingRedis())
        with pytest.raises(QueueUnavailableError):
            asyncio.run(q.push("j1"))

    def test_depth_redis_error_raises_unavailable(self):
        q = RedisJobQueue(_FailingRedis())
        with pytest.raises(QueueUnavailableError):
            asyncio.run(q.depth())

    def test_pop_redis_error_raises_unavailable(self):
        q = RedisJobQueue(_FailingRedis())
        with pytest.raises(QueueUnavailableError):
            asyncio.run(q.pop(timeout=1))

    def test_unavailable_queue_fails_closed(self):
        q = UnavailableJobQueue()
        for coro in (q.push("x"), q.pop(), q.depth()):
            with pytest.raises(QueueUnavailableError):
                asyncio.run(coro)

    def test_health_check_unavailable(self):
        check = QueueHealthCheck(UnavailableJobQueue())
        result = asyncio.run(check.check())
        assert result.status == "unavailable"
        assert "not reachable" in result.message


@pytest.mark.skipif(not REDIS1, reason="UGA_REDIS_URL not configured")
def test_queue_roundtrip_real_redis_db1():
    from redis.asyncio import Redis

    async def run():
        client = Redis.from_url(REDIS1)
        try:
            await client.delete("uga:job-queue")
            q = RedisJobQueue(client)
            await q.push("job-a")
            await q.push("job-b")
            assert await q.depth() == 2
            # LPUSH+BRPOP → FIFO: job-a pops first
            assert await q.pop(timeout=2) == "job-a"
            assert await q.pop(timeout=2) == "job-b"
            assert await q.depth() == 0
            assert await q.pop(timeout=1) is None
        finally:
            await client.delete("uga:job-queue")
            await client.aclose()

    asyncio.run(run())


@pytest.mark.skipif(not REDIS1, reason="UGA_REDIS_URL not configured")
def test_health_check_connected_real_redis():
    from redis.asyncio import Redis

    async def run():
        client = Redis.from_url(REDIS1)
        try:
            await client.delete("uga:job-queue")
            result = await QueueHealthCheck(RedisJobQueue(client)).check()
            assert result.status == "connected"
            assert "depth=0" in result.message
        finally:
            await client.aclose()

    asyncio.run(run())


class TestWorkerEntryPoint:
    def test_amain_without_database_returns_error(self, monkeypatch):
        import app.workers.__main__ as wm
        from app.core.config import Settings

        monkeypatch.setattr(
            wm, "get_settings",
            lambda: Settings(_env_file=None, environment="test",
                             database_url=None, redis_url=None,
                             api_key="test-only-dummy-key"),
        )
        assert asyncio.run(wm._amain()) == 2

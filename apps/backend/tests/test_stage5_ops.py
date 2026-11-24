"""Stage 5 tests: liveness, scheduler single-owner lock, ops visibility,
cooperative running-job cancellation, request-ID logging."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.core.errors import ConflictError
from app.core.logging import RequestIdFilter
from app.database.models import Base, Job, JobEvent
from app.jobs.queue import QueueUnavailableError
from app.main import create_app
from app.schemas.job import JobCreate
from app.schemas.project import ProjectCreate
from app.services.job import JobService
from app.services.ops import OpsService
from app.services.project import ProjectService
from app.workers.engine import WorkerEngine
from app.workers.handlers import register_handler
from app.workers.scheduler import SCHEDULER_ADVISORY_LOCK_KEY, scheduler_tick

TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")


class FakeQueue:
    def __init__(self):
        self.pushed: list[str] = []

    async def push(self, job_id):
        self.pushed.append(job_id)

    async def pop(self, timeout=None):
        return self.pushed.pop(0) if self.pushed else None

    async def depth(self):
        return len(self.pushed)


class FakeRedis:
    def __init__(self, data=None):
        self.data = data or {}

    async def hgetall(self, key):
        return self.data.get(key, {})

    async def hget(self, key, field):
        entry = self.data.get(key, {})
        return entry.get(field) if isinstance(entry, dict) else None


@pytest.fixture
def engine_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys = ON;")
    Base.metadata.create_all(bind=engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = sf()
    project = ProjectService(session).create_project(ProjectCreate(name="S5"))
    session.close()
    yield sf, project.id
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys = OFF;")
        Base.metadata.drop_all(bind=conn)


def _mk_job(sf, pid, **kw):
    s = sf()
    try:
        return JobService(s, FakeQueue()).create_job(
            JobCreate(job_type=kw.pop("job_type", "t.ok"), **kw),
            project_id=pid, actor="test",
        ).id
    finally:
        s.close()


def _job(sf, jid):
    s = sf()
    try:
        return s.get(Job, jid)
    finally:
        s.close()


# ── liveness / request id ────────────────────────────────────────────────


def test_liveness_endpoint_no_dependencies():
    from httpx import ASGITransport, AsyncClient

    async def go():
        app = create_app(Settings(
            _env_file=None, environment="test",
            api_key="k", database_url=None, redis_url=None,
        ))
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://t"
            ) as client:
                return await client.get("/api/v1/health/live")

    resp = asyncio.run(go())
    assert resp.status_code == 200
    assert resp.json() == {"status": "alive"}


def test_request_id_header_and_log_filter():
    from httpx import ASGITransport, AsyncClient

    async def go():
        app = create_app(Settings(
            _env_file=None, environment="test",
            api_key="k", database_url=None, redis_url=None,
        ))
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://t",
                headers={"X-Request-ID": "rid-123"},
            ) as client:
                return await client.get("/api/v1/health/live")

    resp = asyncio.run(go())
    assert resp.headers["x-request-id"] == "rid-123"

    rec = logging.LogRecord("t", logging.INFO, "", 0, "m", (), None)
    RequestIdFilter().filter(rec)
    assert rec.request_id == "-"


# ── scheduler single-owner lock (PostgreSQL only) ────────────────────────


@pytest.mark.skipif(not TEST_DB, reason="UGA_TEST_DATABASE_URL not set")
def test_scheduler_advisory_lock_single_owner():
    engine = create_engine(TEST_DB)
    sf = sessionmaker(bind=engine)
    # Hold the transaction-scoped lock on a dedicated open connection.
    holder = engine.connect()
    try:
        assert holder.execute(
            text("SELECT pg_try_advisory_xact_lock(:k)"),
            {"k": SCHEDULER_ADVISORY_LOCK_KEY},
        ).scalar()
        res = asyncio.run(scheduler_tick(sf))
        assert res["locked_out"] == 1
        assert res["promoted"] == res["materialized"] == res["redispatched"] == 0
    finally:
        holder.rollback()  # releases the xact lock
        holder.close()
    res = asyncio.run(scheduler_tick(sf))
    assert res["locked_out"] == 0


# ── ops visibility ───────────────────────────────────────────────────────


def test_ops_reports_scheduler_and_stale_queued(engine_db):
    sf, pid = engine_db
    tick = {
        "worker_id": "w1",
        "last_tick_at": datetime.now(timezone.utc).isoformat(),
        "promoted": 2, "materialized": 1, "redispatched": 0,
    }
    redis = FakeRedis({"uga:scheduler": {"tick": json.dumps(tick)}})
    s = sf()
    ops = OpsService(s, FakeQueue(), redis)
    ov = asyncio.run(ops.overview())
    s.close()
    assert ov["scheduler"]["alive"] is True
    assert ov["scheduler"]["worker_id"] == "w1"
    assert ov["scheduler_store"] == "available"
    assert ov["stale_queued_jobs"] == 0


def test_ops_stale_scheduler_and_stale_queued_count(engine_db):
    sf, pid = engine_db
    old = (datetime.now(timezone.utc) - timedelta(seconds=900)).isoformat()
    tick = {"worker_id": "w1", "last_tick_at": old}
    redis = FakeRedis({"uga:scheduler": {"tick": json.dumps(tick)}})
    jid = _mk_job(sf, pid)
    s = sf()
    job = s.get(Job, jid)
    job.status = "queued"
    job.updated_at = datetime.now(timezone.utc) - timedelta(seconds=600)
    s.commit()
    ops = OpsService(s, FakeQueue(), redis)
    ov = asyncio.run(ops.overview())
    s.close()
    assert ov["scheduler"]["alive"] is False
    assert ov["stale_queued_jobs"] == 1


# ── cooperative cancellation ─────────────────────────────────────────────


def _set_running(sf, jid, worker="w-x"):
    s = sf()
    try:
        job = s.get(Job, jid)
        job.status = "running"
        job.locked_by = worker
        job.locked_until = datetime.now(timezone.utc) + timedelta(seconds=120)
        job.attempt_count = 1
        s.commit()
    finally:
        s.close()


def test_cancel_running_job_sets_flag_not_status(engine_db):
    sf, pid = engine_db
    jid = _mk_job(sf, pid)
    _set_running(sf, jid)
    s = sf()
    job = JobService(s, FakeQueue()).cancel_job(jid, pid, actor="op")
    s.close()
    assert job.status == "running"
    assert job.cancel_requested_at is not None
    assert job.cancel_requested_by == "op"
    s = sf()
    types = [e.event_type for e in s.scalars(
        select(JobEvent).where(JobEvent.job_id == jid).order_by(JobEvent.seq))]
    s.close()
    assert "cancel_requested" in types


def test_double_cancel_running_conflicts(engine_db):
    sf, pid = engine_db
    jid = _mk_job(sf, pid)
    _set_running(sf, jid)
    s = sf()
    JobService(s, FakeQueue()).cancel_job(jid, pid, actor="op")
    s.close()
    s = sf()
    with pytest.raises(ConflictError):
        JobService(s, FakeQueue()).cancel_job(jid, pid, actor="op2")
    s.close()


def test_cancel_queued_job_still_transitions(engine_db):
    sf, pid = engine_db
    jid = _mk_job(sf, pid)
    s = sf()
    JobService(s, FakeQueue()).cancel_job(jid, pid, actor="op")
    s.close()
    assert _job(sf, jid).status == "cancelled"


def test_engine_cancels_running_handler(engine_db):
    sf, pid = engine_db
    started = threading.Event()

    async def slow(payload, ctx):
        started.set()
        await asyncio.sleep(60)

    register_handler("t.slowcancel", slow)
    jid = _mk_job(sf, pid, job_type="t.slowcancel")
    s = sf()
    asyncio.run(JobService(s, FakeQueue()).enqueue_job(jid, pid, "w"))
    s.close()

    eng = WorkerEngine(sf, FakeQueue(), worker_id="w-cancel",
                       poll_interval=0.05)
    done = threading.Event()

    def run():
        asyncio.run(eng._execute(jid))
        done.set()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    assert started.wait(10), "handler never started"

    s = sf()
    JobService(s, FakeQueue()).cancel_job(jid, pid, actor="op")
    s.close()

    assert done.wait(15), "engine did not finish after cancel"
    t.join(15)
    job = _job(sf, jid)
    assert job.status == "cancelled"
    assert job.completed_at is not None


def test_cancel_requested_before_claim_skips_handler(engine_db):
    sf, pid = engine_db
    ran = []

    async def handler(payload, ctx):
        ran.append(1)

    register_handler("t.flagged", handler)
    jid = _mk_job(sf, pid, job_type="t.flagged")
    s = sf()
    svc = JobService(s, FakeQueue())
    asyncio.run(svc.enqueue_job(jid, pid, "w"))
    # Simulate: queued -> running claim happened on a dead worker, then
    # cancel flag set before this worker re-claims.
    job = s.get(Job, jid)
    job.status = "running"
    job.locked_by = "w-dead"
    job.locked_until = datetime.now(timezone.utc) - timedelta(seconds=1)
    s.commit()
    svc.cancel_job(jid, pid, actor="op")
    # Lease recovery would normally requeue; emulate by resetting to queued
    # while keeping the flag, as recover_abandoned does.
    job = s.get(Job, jid)
    job.status = "queued"
    job.locked_by = None
    job.locked_until = None
    s.commit()
    s.close()

    eng = WorkerEngine(sf, FakeQueue(), worker_id="w-new", poll_interval=0.05)
    asyncio.run(eng._execute(jid))
    job = _job(sf, jid)
    assert job.status == "cancelled"
    assert ran == []


def test_cancel_flag_makes_retry_path_cancel(engine_db):
    """A job that fails while a cancel is pending ends cancelled, not pending."""
    sf, pid = engine_db

    async def slow_boom(payload, ctx):
        await asyncio.sleep(0.3)
        raise RuntimeError("boom")

    register_handler("t.boomcancel", slow_boom)
    jid = _mk_job(sf, pid, job_type="t.boomcancel", max_attempts=3)
    s = sf()
    asyncio.run(JobService(s, FakeQueue()).enqueue_job(jid, pid, "w"))
    s.close()

    eng = WorkerEngine(sf, FakeQueue(), worker_id="w-b", poll_interval=0.05)
    done = threading.Event()

    def run():
        asyncio.run(eng._execute(jid))
        done.set()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    # Set the flag while the handler is still sleeping (0.3s window).
    import time
    time.sleep(0.1)
    s = sf()
    job = s.get(Job, jid)
    job.cancel_requested_at = datetime.now(timezone.utc)
    job.cancel_requested_by = "op"
    s.commit()
    s.close()
    t.join(15)
    assert done.is_set()
    job = _job(sf, jid)
    # The exception path consults the flag before scheduling a retry.
    assert job.status == "cancelled"

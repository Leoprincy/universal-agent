"""Stage 4 reliability tests: stuck-queue redispatch, retry cycles,
cancellation, worker-loop resilience under queue outages."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.models import (
    Base,
    Job,
    JobEvent,
    JobOutboxEvent,
)
from app.jobs.queue import QueueUnavailableError
from app.schemas.job import JobCreate
from app.schemas.project import ProjectCreate
from app.services.job import JobService
from app.services.project import ProjectService
from app.workers.engine import WorkerEngine
from app.workers.handlers import register_handler
from app.workers.publisher import MAX_OUTBOX_ATTEMPTS, publish_pending
from app.workers.scheduler import STALE_QUEUED_GRACE_SECONDS, scheduler_tick
from app.database.connection import DatabaseConnection
from app.database.redis_connection import RedisConnection


class FakeQueue:
    def __init__(self, fail: bool = False):
        self.pushed: list[str] = []
        self.fail = fail

    async def push(self, job_id: str) -> None:
        if self.fail:
            raise QueueUnavailableError("redis down")
        self.pushed.append(job_id)

    async def pop(self, timeout=None):
        if self.fail:
            raise QueueUnavailableError("redis down")
        return self.pushed.pop(0) if self.pushed else None

    async def depth(self) -> int:
        if self.fail:
            raise QueueUnavailableError("redis down")
        return len(self.pushed)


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
    project = ProjectService(session).create_project(ProjectCreate(name="S4"))
    session.close()
    yield sf, project.id
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys = OFF;")
        Base.metadata.drop_all(bind=conn)


def _mk_job(sf, project_id, **kw):
    s = sf()
    try:
        job = JobService(s, FakeQueue()).create_job(
            JobCreate(job_type=kw.pop("job_type", "s4.ok"), **kw),
            project_id=project_id, actor="test",
        )
        return job.id
    finally:
        s.close()


def _enqueue(sf, project_id, job_id):
    s = sf()
    try:
        asyncio.run(JobService(s, FakeQueue()).enqueue_job(job_id, project_id, "w"))
    finally:
        s.close()


def _job(sf, job_id):
    s = sf()
    try:
        j = s.get(Job, job_id)
        return j
    finally:
        s.close()


def _age_queued(sf, job_id, seconds: float):
    """Simulate a job that has been `queued` (undelivered) for `seconds`."""
    s = sf()
    try:
        job = s.get(Job, job_id)
        job.updated_at = datetime.now(timezone.utc) - timedelta(seconds=seconds)
        # age the published outbox row too, so it counts as 'recent' only
        # within the grace window
        for row in s.scalars(
            select(JobOutboxEvent).where(JobOutboxEvent.job_id == job_id)
        ):
            if row.published_at is not None:
                row.published_at = datetime.now(timezone.utc) - timedelta(
                    seconds=seconds
                )
        s.commit()
    finally:
        s.close()


async def _noop(payload, ctx):
    return "ok"


class TestStaleQueuedRedispatch:
    def test_stale_queued_job_gets_new_outbox(self, engine_db):
        """Worker crash between pop and claim → job stuck `queued`;
        scheduler must re-dispatch it through the outbox."""
        sf, pid = engine_db
        register_handler("s4.ok", _noop)
        jid = _mk_job(sf, pid)
        _enqueue(sf, pid, jid)
        # simulate lost Redis entry: publish outbox, then drop the queue
        # item without the worker claiming (entry 'consumed' by crash)
        q = FakeQueue()
        asyncio.run(publish_pending(sf, q))
        assert q.pushed == [jid]
        q.pushed.clear()  # crash: entry gone, job still 'queued'
        _age_queued(sf, jid, STALE_QUEUED_GRACE_SECONDS + 60)

        res = asyncio.run(scheduler_tick(sf))
        assert res["redispatched"] == 1

        # fresh pending outbox row exists and publisher delivers again
        s = sf()
        pending = s.scalars(
            select(JobOutboxEvent).where(
                (JobOutboxEvent.job_id == jid)
                & (JobOutboxEvent.status == "pending")
            )
        ).all()
        assert len(pending) == 1
        s.close()
        q2 = FakeQueue()
        asyncio.run(publish_pending(sf, q2))
        assert q2.pushed == [jid]

        # worker now completes the recovered job
        eng = WorkerEngine(sf, q2, worker_id="s4-w")
        asyncio.run(eng._execute(jid))
        assert _job(sf, jid).status == "completed"

    def test_fresh_queued_job_not_redispatched(self, engine_db):
        sf, pid = engine_db
        jid = _mk_job(sf, pid)
        _enqueue(sf, pid, jid)
        res = asyncio.run(scheduler_tick(sf))
        assert res["redispatched"] == 0
        s = sf()
        assert s.scalar(
            select(func.count()).select_from(JobOutboxEvent).where(
                JobOutboxEvent.job_id == jid
            )
        ) == 1  # only the original dispatch row
        s.close()

    def test_pending_outbox_blocks_duplicate_redispatch(self, engine_db):
        sf, pid = engine_db
        jid = _mk_job(sf, pid)
        _enqueue(sf, pid, jid)  # outbox row pending, never published
        _age_queued(sf, jid, STALE_QUEUED_GRACE_SECONDS + 60)
        res = asyncio.run(scheduler_tick(sf))
        assert res["redispatched"] == 0
        s = sf()
        assert s.scalar(
            select(func.count()).select_from(JobOutboxEvent).where(
                JobOutboxEvent.job_id == jid
            )
        ) == 1
        s.close()

    def test_recently_published_not_redispatched(self, engine_db):
        sf, pid = engine_db
        jid = _mk_job(sf, pid)
        _enqueue(sf, pid, jid)
        asyncio.run(publish_pending(sf, FakeQueue()))
        # aged updated_at but published_at within grace → skip
        s = sf()
        job = s.get(Job, jid)
        job.updated_at = datetime.now(timezone.utc) - timedelta(
            seconds=STALE_QUEUED_GRACE_SECONDS + 60
        )
        s.commit()
        s.close()
        res = asyncio.run(scheduler_tick(sf))
        assert res["redispatched"] == 0

    def test_future_scheduled_queued_job_skipped(self, engine_db):
        sf, pid = engine_db
        jid = _mk_job(
            sf, pid,
            scheduled_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        _enqueue(sf, pid, jid)
        asyncio.run(publish_pending(sf, FakeQueue()))
        _age_queued(sf, jid, STALE_QUEUED_GRACE_SECONDS + 60)
        res = asyncio.run(scheduler_tick(sf))
        assert res["redispatched"] == 0

    def test_redispatch_event_is_audited(self, engine_db):
        sf, pid = engine_db
        jid = _mk_job(sf, pid)
        _enqueue(sf, pid, jid)
        asyncio.run(publish_pending(sf, FakeQueue()))
        _age_queued(sf, jid, STALE_QUEUED_GRACE_SECONDS + 60)
        res = asyncio.run(scheduler_tick(sf))
        assert res["redispatched"] == 1
        s = sf()
        ev = s.scalars(
            select(JobEvent)
            .where(JobEvent.job_id == jid)
            .order_by(JobEvent.seq.desc())
        ).first()
        s.close()
        assert ev.event_type == "queued" and "redispatch" in (ev.message or "")


class TestRetryCycle:
    def test_fail_then_succeed_across_attempts(self, engine_db):
        """Full retry cycle: fail → pending/backoff → promote → requeue →
        succeed, with attempt counting and audit intact."""
        sf, pid = engine_db
        state = {"n": 0}

        async def flaky(payload, ctx):
            state["n"] += 1
            if state["n"] == 1:
                raise RuntimeError("transient")
            return "ok"

        register_handler("s4.flaky", flaky)
        jid = _mk_job(sf, pid, job_type="s4.flaky", max_attempts=3)
        _enqueue(sf, pid, jid)
        eng = WorkerEngine(sf, FakeQueue(), worker_id="s4-w")

        asyncio.run(eng._execute(jid))
        job = _job(sf, jid)
        assert job.status == "pending" and job.attempt_count == 1
        assert job.scheduled_at is not None

        # fast-forward the backoff and let the scheduler promote it
        s = sf()
        job_row = s.get(Job, jid)
        job_row.scheduled_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        s.commit()
        s.close()
        assert asyncio.run(scheduler_tick(sf))["promoted"] == 1

        # publish + execute second attempt
        # (outbox may contain the original enqueue row plus the retry
        # promotion row — duplicate pushes are harmless: claims dedupe)
        q = FakeQueue()
        asyncio.run(publish_pending(sf, q))
        assert q.pushed and set(q.pushed) == {jid}
        asyncio.run(eng._execute(jid))
        job = _job(sf, jid)
        assert job.status == "completed" and job.attempt_count == 2
        assert state["n"] == 2

        s = sf()
        types = [
            e.event_type
            for e in s.scalars(
                select(JobEvent)
                .where(JobEvent.job_id == jid)
                .order_by(JobEvent.seq)
            )
        ]
        s.close()
        assert types == [
            "created", "queued", "started", "failed",
            "queued", "started", "completed",
        ], types

    def test_outbox_retry_until_max_attempts(self, engine_db):
        """Queue down: outbox rows stay pending with attempts counted;
        after MAX_OUTBOX_ATTEMPTS they are marked failed (no infinite spin)."""
        sf, pid = engine_db
        jid = _mk_job(sf, pid)
        _enqueue(sf, pid, jid)
        bad = FakeQueue(fail=True)
        for _ in range(MAX_OUTBOX_ATTEMPTS):
            asyncio.run(publish_pending(sf, bad))
        s = sf()
        row = s.scalar(
            select(JobOutboxEvent).where(JobOutboxEvent.job_id == jid)
        )
        s.close()
        assert row.status == "failed" and row.attempts == MAX_OUTBOX_ATTEMPTS
        # job itself is still 'queued' in PG — redispatch will pick it up
        # after grace, but the failed outbox row blocks nothing new
        _age_queued(sf, jid, STALE_QUEUED_GRACE_SECONDS + 60)
        # the failed row is not 'pending' and published_at is NULL, so a
        # fresh dispatch row is allowed
        res = asyncio.run(scheduler_tick(sf))
        assert res["redispatched"] == 1


class TestCancellationAndClaimSafety:
    def test_cancelled_queued_job_never_executes(self, engine_db):
        sf, pid = engine_db
        ran = {"n": 0}

        async def spy(payload, ctx):
            ran["n"] += 1

        register_handler("s4.spy", spy)
        jid = _mk_job(sf, pid, job_type="s4.spy")
        _enqueue(sf, pid, jid)
        s = sf()
        JobService(s, FakeQueue()).cancel_job(jid, pid, "w")
        s.close()
        eng = WorkerEngine(sf, FakeQueue(), worker_id="s4-w")
        asyncio.run(eng._execute(jid))  # stale queue entry popped
        assert ran["n"] == 0
        assert _job(sf, jid).status == "cancelled"

    def test_claim_locks_running_job(self, engine_db):
        """Second claim attempt while running returns None (no double-run)."""
        sf, pid = engine_db
        jid = _mk_job(sf, pid)
        s = sf()
        job = s.get(Job, jid)
        job.status = "running"
        job.locked_by = "other"
        job.locked_until = datetime.now(timezone.utc) + timedelta(minutes=5)
        s.commit()
        s.close()
        eng = WorkerEngine(sf, FakeQueue(), worker_id="s4-w")
        assert eng._claim(jid) is None

    def test_worker_loop_survives_queue_outage(self, engine_db):
        """BRPOP raising QueueUnavailableError must not kill the loop."""
        asyncio.run(self._outage(engine_db))

    async def _outage(self, engine_db):
        sf, _pid = engine_db
        eng = WorkerEngine(
            sf, FakeQueue(fail=True), worker_id="s4-w",
            poll_interval=0.05, recovery_interval=60,
        )
        task = asyncio.create_task(eng.run())
        try:
            await asyncio.sleep(0.4)
            assert not task.done()  # still alive despite repeated errors
        finally:
            eng.stop()
            await asyncio.wait_for(task, timeout=5)


class TestDependencyFailureBounds:
    """Health checks must fail closed and bounded, never hang."""

    def test_redis_check_unreachable_is_bounded(self):
        conn = RedisConnection("redis://127.0.0.1:1/0")  # discard port
        t0 = datetime.now()
        health = asyncio.run(conn.check())
        elapsed = (datetime.now() - t0).total_seconds()
        assert health.status == "unavailable"
        assert elapsed < 10  # connect timeout is 2s; generous bound

    def test_redis_check_not_configured(self):
        health = asyncio.run(RedisConnection(None).check())
        assert health.status == "not_configured"

    def test_db_check_unreachable_is_bounded(self):
        db = DatabaseConnection(
            "postgresql+psycopg2://u:p@127.0.0.1:1/db",
            pool_timeout=2.0,
        )
        t0 = datetime.now()
        health = asyncio.run(db.check())
        elapsed = (datetime.now() - t0).total_seconds()
        assert health.status == "unavailable"
        assert elapsed < 10
        db.close()

    def test_db_check_not_configured(self):
        health = asyncio.run(DatabaseConnection(None).check())
        assert health.status == "not_configured"


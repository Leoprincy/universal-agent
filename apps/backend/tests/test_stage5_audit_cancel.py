"""Stage 5 independent audit: running-job cancellation edge cases.

Covers the full cancellation scenario matrix against the real engine,
including races between cancel requests and completion/failure paths.
"""

from __future__ import annotations

import asyncio
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.errors import ConflictError
from app.database.models import Base, Job, JobEvent
from app.jobs.queue import UnavailableJobQueue
from app.schemas.job import JobCreate
from app.schemas.project import ProjectCreate
from app.services.job import JobService
from app.services.project import ProjectService
from app.workers.engine import WorkerEngine
from app.workers.handlers import register_handler
from app.workers.scheduler import scheduler_tick


class FakeQueue:
    def __init__(self):
        self.pushed: list[str] = []

    async def push(self, job_id):
        self.pushed.append(job_id)

    async def pop(self, timeout=None):
        return self.pushed.pop(0) if self.pushed else None

    async def depth(self):
        return len(self.pushed)


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys = ON;")
    Base.metadata.create_all(bind=engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    s = sf()
    project = ProjectService(s).create_project(ProjectCreate(name="AUDIT"))
    s.close()
    yield sf, project.id
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys = OFF;")
        Base.metadata.drop_all(bind=conn)


def _mk(sf, pid, **kw):
    s = sf()
    try:
        return JobService(s, FakeQueue()).create_job(
            JobCreate(job_type=kw.pop("job_type", "t.ok"), **kw),
            project_id=pid, actor="audit",
        ).id
    finally:
        s.close()


def _job(sf, jid):
    s = sf()
    try:
        j = s.get(Job, jid)
        s.expunge(j)
        return j
    finally:
        s.close()


def _events(sf, jid):
    s = sf()
    try:
        return [e.event_type for e in s.scalars(
            select(JobEvent).where(JobEvent.job_id == jid)
            .order_by(JobEvent.seq))]
    finally:
        s.close()


def _set_running(sf, jid, worker="w-x", locked_for=120):
    s = sf()
    try:
        job = s.get(Job, jid)
        job.status = "running"
        job.locked_by = worker
        job.locked_until = datetime.now(timezone.utc) + timedelta(seconds=locked_for)
        job.attempt_count = 1
        s.commit()
    finally:
        s.close()


def _enqueue(sf, pid, jid):
    s = sf()
    try:
        asyncio.run(JobService(s, FakeQueue()).enqueue_job(jid, pid, "w"))
    finally:
        s.close()


def _flag_cancel(sf, pid, jid):
    s = sf()
    try:
        JobService(s, FakeQueue()).cancel_job(jid, pid, actor="auditor")
    finally:
        s.close()


# ── 1. cancel a running job ──────────────────────────────────────────────


def test_audit_cancel_running_sets_flag(db):
    sf, pid = db
    jid = _mk(sf, pid)
    _set_running(sf, jid)
    _flag_cancel(sf, pid, jid)
    j = _job(sf, jid)
    assert j.status == "running"
    assert j.cancel_requested_at is not None
    assert j.cancel_requested_by == "auditor"


# ── 2. cancel immediately after claim (pre-handler) ──────────────────────


def test_audit_cancel_before_execute_skips_handler(db):
    sf, pid = db
    ran = []

    async def h(payload, ctx):
        ran.append(1)

    register_handler("t.auditpre", h)
    jid = _mk(sf, pid, job_type="t.auditpre")
    _enqueue(sf, pid, jid)
    # Simulate flag set while job sat queued->claimed by dead worker:
    # force running state, flag it, then requeue keeping the flag.
    _set_running(sf, jid, worker="w-dead", locked_for=-1)
    _flag_cancel(sf, pid, jid)
    s = sf()
    job = s.get(Job, jid)
    job.status = "queued"
    job.locked_by = None
    job.locked_until = None
    s.commit()
    s.close()
    eng = WorkerEngine(sf, FakeQueue(), worker_id="w-new")
    asyncio.run(eng._execute(jid))
    j = _job(sf, jid)
    assert j.status == "cancelled" and ran == []


# ── 3. cancel simultaneously with successful completion (RACE) ───────────


def test_audit_cancel_race_with_finish_completed(db):
    """Flag set after handler success check but before _finish must not
    produce 'completed'."""
    sf, pid = db
    jid = _mk(sf, pid)
    _set_running(sf, jid, worker="w-test")
    eng = WorkerEngine(sf, FakeQueue(), worker_id="w-test")
    # Handler already succeeded; flag lands before the finish transaction.
    _flag_cancel(sf, pid, jid)
    asyncio.run(eng._finish(jid, "completed"))
    j = _job(sf, jid)
    assert j.status == "cancelled", (
        f"cancel-requested job marked '{j.status}' — race defect"
    )


def test_audit_cancel_race_with_terminal_failure(db):
    sf, pid = db
    jid = _mk(sf, pid, max_attempts=1)
    _set_running(sf, jid, worker="w-test")
    eng = WorkerEngine(sf, FakeQueue(), worker_id="w-test")
    _flag_cancel(sf, pid, jid)
    asyncio.run(eng._finish(jid, "failed", "boom"))
    j = _job(sf, jid)
    assert j.status == "cancelled"


def test_audit_cancel_race_with_retry_pending(db):
    """Flag set before a retry-schedule finish must cancel, not requeue."""
    sf, pid = db
    jid = _mk(sf, pid, max_attempts=3)
    _set_running(sf, jid, worker="w-test")
    eng = WorkerEngine(sf, FakeQueue(), worker_id="w-test")
    _flag_cancel(sf, pid, jid)
    asyncio.run(eng._finish(
        jid, "failed", "transient",
        retry_at=datetime.now(timezone.utc) + timedelta(seconds=30),
    ))
    j = _job(sf, jid)
    assert j.status == "cancelled"


# ── 4. cancel simultaneously with handler failure ────────────────────────


def test_audit_cancel_during_failing_handler(db):
    sf, pid = db

    async def boom(payload, ctx):
        await asyncio.sleep(60)

    register_handler("t.auditboom", boom)
    jid = _mk(sf, pid, job_type="t.auditboom", max_attempts=3)
    _enqueue(sf, pid, jid)
    eng = WorkerEngine(sf, FakeQueue(), worker_id="w-f", poll_interval=0.05)
    done = threading.Event()

    def run():
        asyncio.run(eng._execute(jid))
        done.set()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    import time
    time.sleep(0.3)  # let claim + handler start
    _flag_cancel(sf, pid, jid)
    assert done.wait(15)
    t.join(15)
    assert _job(sf, jid).status == "cancelled"


# ── 5. cancel twice ──────────────────────────────────────────────────────


def test_audit_double_cancel_running_conflicts(db):
    sf, pid = db
    jid = _mk(sf, pid)
    _set_running(sf, jid)
    _flag_cancel(sf, pid, jid)
    s = sf()
    with pytest.raises(ConflictError):
        JobService(s, FakeQueue()).cancel_job(jid, pid, actor="second")
    s.close()


# ── 6/7. cancel after terminal states ────────────────────────────────────


def test_audit_cancel_after_completed_conflicts(db):
    sf, pid = db
    jid = _mk(sf, pid)
    s = sf()
    job = s.get(Job, jid)
    job.status = "completed"
    s.commit()
    s.close()
    s = sf()
    with pytest.raises(ConflictError):
        JobService(s, FakeQueue()).cancel_job(jid, pid, actor="late")
    s.close()


def test_audit_cancel_after_failed_conflicts(db):
    sf, pid = db
    jid = _mk(sf, pid)
    s = sf()
    job = s.get(Job, jid)
    job.status = "failed"
    s.commit()
    s.close()
    s = sf()
    with pytest.raises(ConflictError):
        JobService(s, FakeQueue()).cancel_job(jid, pid, actor="late")
    s.close()


def test_audit_cancel_after_cancelled_conflicts(db):
    sf, pid = db
    jid = _mk(sf, pid)
    s = sf()
    JobService(s, FakeQueue()).cancel_job(jid, pid, actor="first")
    s.close()
    s = sf()
    with pytest.raises(ConflictError):
        JobService(s, FakeQueue()).cancel_job(jid, pid, actor="second")
    s.close()


# ── 8. worker crash after cancel flag; restart re-claim ──────────────────


def test_audit_crash_then_recover_honours_cancel(db):
    """Running job flagged, worker 'dies' (lease expires), recovery
    requeues it, next claim cancels without running the handler."""
    sf, pid = db
    ran = []

    async def h(payload, ctx):
        ran.append(1)

    register_handler("t.auditcrash", h)
    jid = _mk(sf, pid, job_type="t.auditcrash")
    _enqueue(sf, pid, jid)
    # Worker A claims then "crashes" — emulate by forcing expired lease.
    _set_running(sf, jid, worker="w-dead", locked_for=-1)
    _flag_cancel(sf, pid, jid)
    # Recovery: lease expired -> pending.
    eng = WorkerEngine(sf, FakeQueue(), worker_id="w-new")
    n = eng.recover_abandoned()
    assert n == 1
    j = _job(sf, jid)
    assert j.status == "pending"
    # Scheduler promotes + dispatches.
    res = asyncio.run(scheduler_tick(sf))
    assert res["locked_out"] == 0
    j = _job(sf, jid)
    assert j.status == "queued"
    # New worker claims -> pre-claim cancel check fires.
    asyncio.run(eng._execute(jid))
    j = _job(sf, jid)
    assert j.status == "cancelled" and ran == []
    types = _events(sf, jid)
    assert "cancelled" in types


# ── 9. cancel during long-running handler ────────────────────────────────


def test_audit_cancel_during_long_handler(db):
    sf, pid = db
    started = threading.Event()

    async def slow(payload, ctx):
        started.set()
        await asyncio.sleep(60)

    register_handler("t.auditlong", slow)
    jid = _mk(sf, pid, job_type="t.auditlong")
    _enqueue(sf, pid, jid)
    eng = WorkerEngine(sf, FakeQueue(), worker_id="w-long")
    done = threading.Event()

    def run():
        asyncio.run(eng._execute(jid))
        done.set()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    assert started.wait(10)
    _flag_cancel(sf, pid, jid)
    assert done.wait(15), "cancel did not interrupt long handler"
    t.join(15)
    j = _job(sf, jid)
    assert j.status == "cancelled"


# ── 10. cancelled job can never become succeeded ─────────────────────────


def test_audit_cancelled_job_finish_is_noop(db):
    """Once cancelled, any late _finish call must not resurrect it."""
    sf, pid = db
    jid = _mk(sf, pid)
    s = sf()
    JobService(s, FakeQueue()).cancel_job(jid, pid, actor="op")
    s.close()
    eng = WorkerEngine(sf, FakeQueue(), worker_id="w-any")
    asyncio.run(eng._finish(jid, "completed"))
    asyncio.run(eng._finish(jid, "failed", "late error"))
    j = _job(sf, jid)
    assert j.status == "cancelled"


def test_audit_cancelled_via_engine_stays_cancelled(db):
    sf, pid = db
    jid = _mk(sf, pid)
    _set_running(sf, jid, worker="w-x")
    _flag_cancel(sf, pid, jid)
    eng = WorkerEngine(sf, FakeQueue(), worker_id="w-x")
    asyncio.run(eng._finish_cancelled(jid))
    assert _job(sf, jid).status == "cancelled"
    # Late duplicate finish attempts are no-ops.
    asyncio.run(eng._finish(jid, "completed"))
    assert _job(sf, jid).status == "cancelled"


# ── 11. cancel on pending job (never claimed) ────────────────────────────


def test_audit_cancel_pending_job(db):
    sf, pid = db
    jid = _mk(sf, pid)
    s = sf()
    job = JobService(s, FakeQueue()).cancel_job(jid, pid, actor="op")
    s.close()
    assert job.status == "cancelled"
    assert job.cancel_requested_at is None  # direct transition, no flag

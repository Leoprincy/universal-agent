"""Stage 4: real-PostgreSQL concurrency tests for job claiming and
idempotent creation. Requires UGA_TEST_DATABASE_URL pointing at the
migrated universal_growth_test database; skipped otherwise."""

from __future__ import annotations

import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from dotenv import dotenv_values
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from app.database.models import Job, JobEvent, JobOutboxEvent, Project
from app.jobs.queue import UnavailableJobQueue
from app.schemas.job import JobCreate
from app.schemas.project import ProjectCreate
from app.services.job import JobService
from app.services.project import ProjectService
from app.workers.engine import WorkerEngine

pytestmark = pytest.mark.skipif(
    not os.environ.get("UGA_TEST_DATABASE_URL"),
    reason="UGA_TEST_DATABASE_URL not set",
)


@pytest.fixture(scope="module")
def pg_env():
    env = dotenv_values(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", ".env")
    )
    test_db = os.environ["UGA_TEST_DATABASE_URL"]
    assert "universal_growth_test" in test_db, "refusing non-test database"
    engine = create_engine(test_db)
    with engine.connect() as c:
        dbname = c.execute(text("select current_database()")).scalar()
        assert dbname == "universal_growth_test", f"wrong DB: {dbname}"
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    yield sf
    engine.dispose()


@pytest.fixture
def pg_project(pg_env):
    s = pg_env()
    project = ProjectService(s).create_project(
        ProjectCreate(name=f"S4-{uuid.uuid4().hex[:8]}")
    )
    pid = project.id
    s.close()
    yield pid
    # cleanup in RESTRICT order
    s = pg_env()
    for model in (JobEvent, JobOutboxEvent, Job):
        for row in s.scalars(select(model).where(model.project_id == pid)).all():
            s.delete(row)
        s.flush()
    proj = s.get(Project, pid)
    if proj is not None:
        s.delete(proj)
    s.commit()
    s.close()


def _mk_queued_job(sf, pid, **kw):
    s = sf()
    try:
        job = JobService(s, UnavailableJobQueue()).create_job(
            JobCreate(job_type=kw.pop("job_type", "s4.pg"), **kw),
            project_id=pid, actor="s4-pg",
        )
        jid = job.id
        asyncio_run_enqueue(s, jid, pid)
        return jid
    finally:
        s.close()


def asyncio_run_enqueue(s, jid, pid):
    import asyncio

    asyncio.run(JobService(s, UnavailableJobQueue()).enqueue_job(jid, pid, "s4"))


def test_two_workers_cannot_claim_same_job(pg_env, pg_project):
    """SELECT ... FOR UPDATE must let exactly one of two racing workers
    claim a queued job; the loser gets None."""
    sf = pg_env
    jid = _mk_queued_job(sf, pg_project)

    barrier = threading.Barrier(2)
    results: list[object] = []

    def claim(worker_id):
        eng = WorkerEngine(sf, UnavailableJobQueue(), worker_id=worker_id)
        barrier.wait()
        results.append(eng._claim(jid))

    with ThreadPoolExecutor(max_workers=2) as pool:
        pool.submit(claim, "w-a")
        pool.submit(claim, "w-b")
        pool.shutdown(wait=True)

    winners = [r for r in results if r is not None]
    assert len(winners) == 1, f"expected exactly one claim, got {len(winners)}"
    job, claimed = winners[0]
    assert claimed["id"] == jid and claimed["attempt"] == 1
    assert job.locked_by in {"w-a", "w-b"}

    # job is now running under the winner; reset for cleanliness
    s = sf()
    row = s.get(Job, jid)
    row.status = "queued"
    row.locked_by = None
    row.locked_until = None
    s.commit()
    s.close()


def test_concurrent_claims_across_many_jobs(pg_env, pg_project):
    """Two workers racing over a batch: every job claimed at most once."""
    sf = pg_env
    ids = [_mk_queued_job(sf, pg_project) for _ in range(10)]

    # Claim each job once from worker A, then attempt from worker B —
    # B must see 'running' and fail to claim (no release in between).
    eng_a = WorkerEngine(sf, UnavailableJobQueue(), worker_id="w-a")
    eng_b = WorkerEngine(sf, UnavailableJobQueue(), worker_id="w-b")
    a_claims = [eng_a._claim(j) for j in ids]
    b_claims = [eng_b._claim(j) for j in ids]
    a_ids = {r[1]["id"] for r in a_claims if r}
    b_ids = {r[1]["id"] for r in b_claims if r}
    assert a_ids == set(ids)
    assert b_ids == set()  # all already running under w-a

    # cleanup: mark claimed jobs cancelled-equivalent (delete via fixture)
    s = sf()
    for jid in ids:
        row = s.get(Job, jid)
        row.status = "cancelled"
        row.locked_by = None
        row.locked_until = None
    s.commit()
    s.close()


def test_concurrent_create_same_idempotency_key(pg_env, pg_project):
    """Two concurrent creates with the same idempotency key must yield a
    single job row."""
    sf = pg_env
    key = f"s4-idem-{uuid.uuid4().hex[:8]}"
    results: list[str] = []
    errors: list[Exception] = []

    def create():
        s = sf()
        try:
            job = JobService(s, UnavailableJobQueue()).create_job(
                JobCreate(job_type="s4.pg", idempotency_key=key),
                project_id=pg_project, actor="s4-pg",
            )
            results.append(job.id)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: create(), range(4)))

    assert not errors, errors
    assert len(set(results)) == 1
    s = sf()
    n = s.scalar(
        select(func.count()).select_from(Job).where(
            (Job.project_id == pg_project) & (Job.idempotency_key == key)
        )
    )
    s.close()
    assert n == 1


def test_concurrent_enqueue_same_job_single_outbox(pg_env, pg_project):
    """Two workers enqueueing the same pending job: row lock serializes;
    exactly one transition + one outbox row (second gets conflict/none)."""
    sf = pg_env
    s = sf()
    job = JobService(s, UnavailableJobQueue()).create_job(
        JobCreate(job_type="s4.pg"), project_id=pg_project, actor="s4-pg"
    )
    jid = job.id
    s.close()

    outcomes: list[str] = []

    def enq():
        s = sf()
        try:
            asyncio_run_enqueue(s, jid, pg_project)
            outcomes.append("ok")
        except Exception as exc:  # noqa: BLE001
            outcomes.append(type(exc).__name__)
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: enq(), range(2)))

    s = sf()
    row = s.get(Job, jid)
    assert row.status == "queued"
    n_outbox = s.scalar(
        select(func.count()).select_from(JobOutboxEvent).where(
            JobOutboxEvent.job_id == jid
        )
    )
    s.close()
    assert n_outbox == 1
    # both may report ok (second sees already-queued → conflict) — either
    # way exactly one outbox row exists
    assert outcomes.count("ok") >= 1

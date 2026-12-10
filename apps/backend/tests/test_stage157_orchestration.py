"""Stage 15.7 — multi-product orchestration tests."""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="no test db")

from app.database.models import (
    Job,
    OrchestrationRun,
    OrchestrationStep,
    Project,
)
from app.services.orchestration import OrchestrationService
from app.services.portfolio_governance import PortfolioGovernanceError


@pytest.fixture
def session():
    eng = create_engine(TEST_DB)
    S = sessionmaker(bind=eng)
    s = S()
    yield s
    s.close()
    eng.dispose()


def _project(session, owner="default", **kw) -> Project:
    defaults = dict(
        name="o157-" + uuid.uuid4().hex[:8],
        slug="o157-" + uuid.uuid4().hex[:8],
        category="saas", status="active", owner=owner,
        target_audience="SMB",
    )
    defaults.update(kw)
    p = Project(**defaults)
    session.add(p)
    session.commit()
    return p


def _run(session, owner="default", steps=None):
    p1 = _project(session, owner=owner)
    p2 = _project(session, owner=owner)
    svc = OrchestrationService(session)
    return svc, p1, p2


def test_create_run_multi_project(session):
    svc, p1, p2 = _run(session)
    out = svc.create_run(
        "default", "portfolio objective",
        [
            {"project_id": p1.id, "action": "noop.verify"},
            {"project_id": p2.id, "action": "noop.verify"},
        ],
        actor="default",
    )
    run = out["run"]
    assert run["status"] == "planned"
    assert len(run["steps"]) == 2
    assert {s["project_id"] for s in run["steps"]} == {p1.id, p2.id}


def test_idempotency_dedup(session):
    svc, p1, _ = _run(session)
    kw = dict(idempotency_key="orch-" + uuid.uuid4().hex[:8])
    svc.create_run("default", "obj",
                   [{"project_id": p1.id, "action": "noop.verify"}],
                   actor="default", **kw)
    out2 = svc.create_run("default", "obj",
                          [{"project_id": p1.id, "action": "noop.verify"}],
                          actor="default", **kw)
    assert out2["deduplicated"] is True
    count = len(session.scalars(
        select(OrchestrationRun).where(
            OrchestrationRun.idempotency_key == kw["idempotency_key"])
    ).all())
    assert count == 1


def test_foreign_project_rejected(session):
    svc, p1, _ = _run(session)
    foreign = _project(session, owner="other-owner")
    with pytest.raises(PortfolioGovernanceError) as e:
        svc.create_run("default", "obj",
                       [{"project_id": foreign.id, "action": "noop.verify"}],
                       actor="default")
    assert e.value.code == "not_found"


def test_invalid_action_rejected(session):
    svc, p1, _ = _run(session)
    with pytest.raises(PortfolioGovernanceError) as e:
        svc.create_run("default", "obj",
                       [{"project_id": p1.id, "action": "rm -rf /"}],
                       actor="default")
    assert e.value.code == "invalid_action"


def test_dependency_ordering(session):
    svc, p1, p2 = _run(session)
    out = svc.create_run(
        "default", "deps",
        [
            {"project_id": p1.id, "action": "noop.verify"},
            {"project_id": p2.id, "action": "noop.verify",
             "depends_on": [0]},
        ],
        actor="default",
    )
    run_id = out["run"]["id"]
    svc.start(run_id, "default")
    session.expire_all()
    steps = session.scalars(
        select(OrchestrationStep)
        .where(OrchestrationStep.run_id == run_id)
        .order_by(OrchestrationStep.seq)).all()
    # step0 dispatched (running w/ job), step1 still pending (dep not done)
    assert steps[0].status == "running"
    assert steps[0].job_id is not None
    assert steps[1].status == "pending"
    # complete step0 -> step1 becomes dispatchable
    svc.complete_step(steps[0].id, ok=True, result={"ok": 1})
    session.expire_all()
    steps = session.scalars(
        select(OrchestrationStep)
        .where(OrchestrationStep.run_id == run_id)
        .order_by(OrchestrationStep.seq)).all()
    assert steps[0].status == "completed"
    assert steps[1].status == "running"
    svc.complete_step(steps[1].id, ok=True, result={"ok": 2})
    session.expire_all()
    run = session.get(OrchestrationRun, run_id)
    assert run.status == "completed"


def test_failed_dependency_skips_dependents(session):
    svc, p1, p2 = _run(session)
    out = svc.create_run(
        "default", "fail-dep",
        [
            {"project_id": p1.id, "action": "noop.verify"},
            {"project_id": p2.id, "action": "noop.verify",
             "depends_on": [0]},
        ],
        actor="default",
    )
    run_id = out["run"]["id"]
    svc.start(run_id, "default")
    session.expire_all()
    st0 = session.scalar(
        select(OrchestrationStep).where(
            OrchestrationStep.run_id == run_id,
            OrchestrationStep.seq == 0))
    svc.complete_step(st0.id, ok=False, error="boom")
    session.expire_all()
    st1 = session.scalar(
        select(OrchestrationStep).where(
            OrchestrationStep.run_id == run_id,
            OrchestrationStep.seq == 1))
    assert st1.status == "skipped"
    run = session.get(OrchestrationRun, run_id)
    assert run.status == "failed"


def test_cancel_marks_pending_cancelled(session):
    svc, p1, p2 = _run(session)
    out = svc.create_run(
        "default", "cancel",
        [
            {"project_id": p1.id, "action": "noop.verify"},
            {"project_id": p2.id, "action": "noop.verify",
             "depends_on": [0]},
        ],
        actor="default",
    )
    run_id = out["run"]["id"]
    svc.start(run_id, "default")
    out2 = svc.cancel(run_id, "default")
    assert out2["status"] == "cancelled"
    # completing the running step after cancel -> cancelled, no dispatch
    session.expire_all()
    st0 = session.scalar(
        select(OrchestrationStep).where(
            OrchestrationStep.run_id == run_id,
            OrchestrationStep.seq == 0))
    svc.complete_step(st0.id, ok=True, result={})
    session.expire_all()
    st1 = session.scalar(
        select(OrchestrationStep).where(
            OrchestrationStep.run_id == run_id,
            OrchestrationStep.seq == 1))
    assert st1.status == "cancelled"


def test_pause_resume_recovery(session):
    svc, p1, p2 = _run(session)
    out = svc.create_run(
        "default", "pause",
        [
            {"project_id": p1.id, "action": "noop.verify"},
            {"project_id": p2.id, "action": "noop.verify",
             "depends_on": [0]},
        ],
        actor="default",
    )
    run_id = out["run"]["id"]
    svc.start(run_id, "default")
    svc.pause(run_id, "default")
    session.expire_all()
    run = session.get(OrchestrationRun, run_id)
    assert run.status == "paused"
    # resume re-dispatches (simulates restart recovery)
    svc.resume(run_id, "default")
    session.expire_all()
    st0 = session.scalar(
        select(OrchestrationStep).where(
            OrchestrationStep.run_id == run_id,
            OrchestrationStep.seq == 0))
    # step0 already had a job; resume must not duplicate it
    jobs = session.scalars(
        select(Job).where(Job.idempotency_key == f"orch-step-{st0.id}")
    ).all()
    assert len(jobs) == 1


def test_partial_failure_isolated(session):
    """One project's step fails; independent other-project step completes."""
    svc, p1, p2 = _run(session)
    out = svc.create_run(
        "default", "partial",
        [
            {"project_id": p1.id, "action": "noop.verify"},
            {"project_id": p2.id, "action": "noop.verify"},
        ],
        actor="default",
    )
    run_id = out["run"]["id"]
    svc.start(run_id, "default")
    session.expire_all()
    steps = session.scalars(
        select(OrchestrationStep)
        .where(OrchestrationStep.run_id == run_id)
        .order_by(OrchestrationStep.seq)).all()
    svc.complete_step(steps[0].id, ok=False, error="p1 failed")
    svc.complete_step(steps[1].id, ok=True, result={"ok": 1})
    session.expire_all()
    run = session.get(OrchestrationRun, run_id)
    assert run.status == "partial"
    # projects are isolated — p2's step completed despite p1 failure
    assert steps[1].status == "completed" or session.get(
        OrchestrationStep, steps[1].id).status == "completed"


def test_owner_isolation_reads(session):
    svc, p1, _ = _run(session)
    out = svc.create_run("default", "obj",
                         [{"project_id": p1.id, "action": "noop.verify"}],
                         actor="default")
    run_id = out["run"]["id"]
    with pytest.raises(PortfolioGovernanceError):
        svc.get_run(run_id, "other-owner")
    with pytest.raises(PortfolioGovernanceError):
        svc.start(run_id, "other-owner")

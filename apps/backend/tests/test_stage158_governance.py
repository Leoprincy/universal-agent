"""Stage 15.8 — governed cross-product execution tests."""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="no test db")

from app.database.models import (
    BudgetReservation,
    OrchestrationApproval,
    OrchestrationControl,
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
        name="g158-" + uuid.uuid4().hex[:8],
        slug="g158-" + uuid.uuid4().hex[:8],
        category="saas", status="active", owner=owner,
        target_audience="SMB", metadata_json={},
    )
    defaults.update(kw)
    p = Project(**defaults)
    session.add(p)
    session.commit()
    return p


def _run(session, owner="default"):
    p = _project(session, owner=owner)
    return OrchestrationService(session), p


def test_approval_required_blocks_dispatch(session):
    svc, p = _run(session)
    out = svc.create_run(
        "default", "governed",
        [{"project_id": p.id, "action": "noop.verify",
          "requires_approval": True}],
        actor="default")
    run_id = out["run"]["id"]
    svc.start(run_id, "default")
    session.expire_all()
    step = session.scalar(select(OrchestrationStep).where(OrchestrationStep.run_id == run_id))
    # no approval yet -> still pending, no job
    assert step.status == "pending"
    assert step.job_id is None


def test_approval_flow_approve_then_execute(session):
    svc, p = _run(session)
    out = svc.create_run(
        "default", "governed",
        [{"project_id": p.id, "action": "noop.verify",
          "requires_approval": True}],
        actor="default")
    run_id = out["run"]["id"]
    svc.start(run_id, "default")
    session.expire_all()
    step = session.scalar(select(OrchestrationStep).where(OrchestrationStep.run_id == run_id))
    ap_out = svc.request_approval(
        step.id, "default", evidence={"src": "test"},
        expected_cost=5.0, risks={"r": "low"}, scope={"s": "internal"})
    ap_id = ap_out["approval"]["id"]
    # dedup
    ap2 = svc.request_approval(step.id, "default")
    assert ap2["deduplicated"] is True
    # approve -> step dispatches
    res = svc.decide_approval(ap_id, "default", approve=True, actor="rev")
    assert res["approval"]["status"] == "approved"
    session.expire_all()
    step = session.get(OrchestrationStep, step.id)
    assert step.status == "running"
    assert step.job_id is not None


def test_approval_denied_skips_step(session):
    svc, p = _run(session)
    out = svc.create_run(
        "default", "governed",
        [{"project_id": p.id, "action": "noop.verify",
          "requires_approval": True},
         {"project_id": p.id, "action": "noop.verify",
          "depends_on": [0]}],
        actor="default")
    run_id = out["run"]["id"]
    svc.start(run_id, "default")
    session.expire_all()
    step0 = session.scalar(
        select(OrchestrationStep).where(
            OrchestrationStep.run_id == run_id,
            OrchestrationStep.seq == 0))
    ap = svc.request_approval(step0.id, "default")["approval"]
    svc.decide_approval(ap["id"], "default", approve=False,
                        actor="rev", reason="too risky")
    session.expire_all()
    st0 = session.get(OrchestrationStep, step0.id)
    st1 = session.scalar(
        select(OrchestrationStep).where(
            OrchestrationStep.run_id == run_id,
            OrchestrationStep.seq == 1))
    assert st0.status == "skipped"
    assert st1.status == "skipped"  # dep failed -> skipped
    run = session.get(type(session.get(OrchestrationStep, step0.id).run_id and __import__('app.database.models', fromlist=['OrchestrationRun']).OrchestrationRun), run_id) if False else None
    from app.database.models import OrchestrationRun
    assert session.get(OrchestrationRun, run_id).status == "failed"


def test_budget_exhaustion_denies(session):
    svc, p = _run(session, owner="default")
    p.metadata_json = {"daily_budget_usd": 10}
    session.commit()
    session.add(BudgetReservation(
        id=str(uuid.uuid4()), project_id=p.id, amount=9.5,
        status="committed",
        idempotency_key="k-" + uuid.uuid4().hex[:8]))
    session.commit()
    out = svc.create_run(
        "default", "costly",
        [{"project_id": p.id, "action": "noop.verify",
          "requires_approval": True,
          "payload": {"expected_cost": 5.0}}],
        actor="default")
    run_id = out["run"]["id"]
    svc.start(run_id, "default")
    session.expire_all()
    step = session.scalar(select(OrchestrationStep).where(OrchestrationStep.run_id == run_id))
    ap = svc.request_approval(step.id, "default",
                              expected_cost=5.0)["approval"]
    res = svc.decide_approval(ap["id"], "default", approve=True,
                              actor="rev")
    assert res["approval"]["status"] == "denied"
    assert res["approval"]["decision_reason"] == "budget_exhausted"


def test_global_pause_blocks_dispatch(session):
    svc, p = _run(session)
    # ensure clean global state
    session.query(OrchestrationControl).delete()
    session.commit()
    out = svc.create_run(
        "default", "paused",
        [{"project_id": p.id, "action": "noop.verify"}],
        actor="default")
    run_id = out["run"]["id"]
    svc.set_global_control(paused=True, reason="maintenance",
                           actor="admin")
    session.commit()
    svc.start(run_id, "default")
    session.expire_all()
    step = session.scalar(select(OrchestrationStep).where(OrchestrationStep.run_id == run_id))
    assert step.status == "pending"
    assert step.job_id is None
    # unpause -> dispatch proceeds
    svc.set_global_control(paused=False, actor="admin")
    session.commit()
    svc.resume(run_id, "default")  # re-dispatch after unpause
    session.expire_all()
    step = session.get(OrchestrationStep, step.id)
    assert step.status == "running"


def test_global_control_persists_and_audits(session):
    svc, _ = _run(session)
    res = svc.set_global_control(execution_disabled=True,
                                 reason="incident", actor="admin")
    assert res["execution_disabled"] is True
    ctl = svc.get_global_control()
    assert ctl["execution_disabled"] is True
    # cleanup
    svc.set_global_control(execution_disabled=False, actor="admin")
    session.commit()


def test_owner_cannot_decide_foreign_approval(session):
    svc, p = _run(session, owner="owner-a")
    out = svc.create_run(
        "owner-a", "g",
        [{"project_id": p.id, "action": "noop.verify",
          "requires_approval": True}],
        actor="owner-a")
    run_id = out["run"]["id"]
    svc.start(run_id, "owner-a")
    session.expire_all()
    step = session.scalar(select(OrchestrationStep).where(OrchestrationStep.run_id == run_id))
    ap = svc.request_approval(step.id, "owner-a")["approval"]
    with pytest.raises(PortfolioGovernanceError):
        svc.decide_approval(ap["id"], "owner-b", approve=True,
                            actor="intruder")

"""Stage 13.7 prioritization & decision intelligence tests."""

from __future__ import annotations

import asyncio
import os
import uuid

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="no test db")

from app.database.models import (
    DecisionRun,
    Experiment,
    FeasibilityAssessment,
    FeasibilityRun,
    GrowthOpportunity,
    GrowthStrategy,
    OpportunityDecision,
    Project,
    ValidationAssessment,
    ValidationRun,
)
from app.schemas.opportunity import OpportunityCreate
from app.services.opportunity import OpportunityService


@pytest.fixture
def session():
    eng = create_engine(TEST_DB)
    S = sessionmaker(bind=eng)
    s = S(); yield s; s.close(); eng.dispose()


@pytest.fixture
def project(session):
    p = Project(name="s137-" + uuid.uuid4().hex[:8],
                slug="s137-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p); session.commit(); session.refresh(p)
    yield p


def _run(session, project_id, parameters=None):
    r = DecisionRun(
        id=str(uuid.uuid4()), project_id=project_id, status="pending",
        parameters_json=parameters, created_by="test")
    session.add(r); session.commit()
    return r


def _sf(session):
    return sessionmaker(bind=session.get_bind())


def _settings():
    # Tests must never hit a real provider — pin the deterministic mock
    # regardless of the developer's .env (local-first default is ollama).
    from app.core.config import Settings
    return Settings(_env_file=None, environment="test", api_key="k",
                    model_provider="mock")


def _opp(session, project_id, **kw):
    data = dict(
        title="dec-" + uuid.uuid4().hex[:8],
        problem_statement="students cannot find same-day shifts",
        hypothesis="a mobile alert loop will lift applications",
        proposed_mechanism="push alerts", target_audience="students",
        category="acquisition",
        estimated_impact="high", estimated_effort="low",
        confidence_score=0.7)
    data.update(kw)
    return OpportunityService(session).create_opportunity(
        OpportunityCreate(**data), project_id=project_id, actor="test")


def _validation(session, project_id, opportunity_id, outcome="validated",
                quality=0.8, contradictions=0, review=False):
    vr = ValidationRun(
        id=str(uuid.uuid4()), project_id=project_id, status="completed",
        created_by="test")
    session.add(vr); session.flush()
    a = ValidationAssessment(
        id=str(uuid.uuid4()), project_id=project_id, run_id=vr.id,
        opportunity_id=opportunity_id, outcome=outcome, status="active",
        evidence_count=3, credible_count=3, fresh_count=3,
        independent_sources=3, duplicate_sources=0,
        contradictions=contradictions, evidence_quality=quality,
        requires_review=review)
    session.add(a); session.commit()
    return a


def _feasibility(session, project_id, opportunity_id,
                 outcome="feasible", score=0.8, risks=None,
                 review=False):
    fr = FeasibilityRun(
        id=str(uuid.uuid4()), project_id=project_id, status="completed",
        created_by="test")
    session.add(fr); session.flush()
    a = FeasibilityAssessment(
        id=str(uuid.uuid4()), project_id=project_id, run_id=fr.id,
        opportunity_id=opportunity_id, outcome=outcome, status="active",
        feasibility_score=score, risk_register=risks,
        requires_review=review)
    session.add(a); session.commit()
    return a


def _strategy(session, project_id):
    s = GrowthStrategy(
        id=str(uuid.uuid4()), project_id=project_id,
        name="strat-" + uuid.uuid4().hex[:6],
        slug="strat-" + uuid.uuid4().hex[:6],
        strategic_vision="grow", target_audience="students",
        time_horizon="90 days", status="active")
    session.add(s); session.commit()
    return s


def _decisions(session, project_id):
    return session.scalars(select(OpportunityDecision).where(
        OpportunityDecision.project_id == project_id)).all()


def _run_engine(session, project_id, parameters=None):
    from app.intelligence.decisions import run_decisions
    run = _run(session, project_id, parameters)
    res = asyncio.run(run_decisions(_sf(session), _settings(), run.id))
    return run, res


def test_run_lifecycle_and_idempotency(session, project):
    _opp(session, project.id)
    run, res = _run_engine(session, project.id)
    assert res["status"] == "completed"
    assert res["decisions_created"] >= 1
    n = len(_decisions(session, project.id))
    res2 = asyncio.run(__import__(
        "app.intelligence.decisions", fromlist=["run_decisions"]
    ).run_decisions(_sf(session), _settings(), run.id))
    assert res2.get("idempotent_replay")
    assert len(_decisions(session, project.id)) == n


def test_score_breakdown_reproduces_score(session, project):
    opp = _opp(session, project.id)
    _validation(session, project.id, opp.id)
    _feasibility(session, project.id, opp.id)
    _, res = _run_engine(session, project.id,
                         {"opportunity_id": opp.id})
    d = [x for x in _decisions(session, project.id)
         if x.opportunity_id == opp.id][0]
    bd = d.score_breakdown
    recomputed = round(sum(
        f["contribution"] for f in bd.values()), 4)
    assert abs(float(d.score) - recomputed) < 0.01
    assert set(bd.keys()) == {
        "evidence_quality", "validation", "feasibility", "impact",
        "effort", "strategic", "confidence", "risk"}
    assert d.metadata_json["system_recommendation"] is True
    assert d.approval_status == "pending"


def test_decision_rules(session, project):
    # rejected validation → reject
    opp_rej = _opp(session, project.id)
    _validation(session, project.id, opp_rej.id, outcome="rejected",
                quality=0.1)
    # contradictions → escalate_review
    opp_contra = _opp(session, project.id)
    _validation(session, project.id, opp_contra.id,
                contradictions=2)
    # no validation → research_further
    opp_none = _opp(session, project.id)
    # validated + feasible + high score → run_experiment
    opp_good = _opp(session, project.id)
    _validation(session, project.id, opp_good.id, quality=0.95)
    _feasibility(session, project.id, opp_good.id, score=0.95)
    _strategy(session, project.id)

    _run_engine(session, project.id)
    by_opp = {d.opportunity_id: d for d in _decisions(session, project.id)}
    assert by_opp[opp_rej.id].decision == "reject"
    assert by_opp[opp_contra.id].decision == "escalate_review"
    assert by_opp[opp_contra.id].requires_review is True
    assert by_opp[opp_none.id].decision == "research_further"
    assert by_opp[opp_good.id].decision == "run_experiment"
    # experiment proposal created as draft, linked
    good = by_opp[opp_good.id]
    assert good.experiment_id is not None
    exp = session.get(Experiment, good.experiment_id)
    assert exp.status == "draft"  # never launched
    assert exp.project_id == project.id


def test_weight_override_changes_ranking(session, project):
    opp_a = _opp(session, project.id, title="A-" + uuid.uuid4().hex[:6])
    opp_b = _opp(session, project.id, title="B-" + uuid.uuid4().hex[:6],
                 estimated_impact="low", estimated_effort="high",
                 confidence_score=0.3)
    _validation(session, project.id, opp_a.id, quality=0.9)
    _validation(session, project.id, opp_b.id, quality=0.9)
    _feasibility(session, project.id, opp_a.id, score=0.9)
    _feasibility(session, project.id, opp_b.id, score=0.9)
    _, res = _run_engine(
        session, project.id,
        {"weights": {"evidence_quality": 1.0}})
    assert res["status"] == "completed"
    d_a = [d for d in _decisions(session, project.id)
           if d.opportunity_id == opp_a.id][0]
    # With only evidence_quality weighted, impact/effort differences
    # vanish — both should score ~equal.
    d_b = [d for d in _decisions(session, project.id)
           if d.opportunity_id == opp_b.id][0]
    assert abs(float(d_a.score) - float(d_b.score)) < 0.05


def test_lifecycle_gate_rejected_opportunity(session, project):
    opp = _opp(session, project.id)
    _validation(session, project.id, opp.id, quality=0.95)
    _feasibility(session, project.id, opp.id, score=0.95)
    # User rejects the opportunity itself (draft → in_review → rejected).
    from app.schemas.opportunity import OpportunityTransition
    svc = OpportunityService(session)
    svc.transition_opportunity(
        opp.id, OpportunityTransition(status="in_review"),
        project_id=project.id, actor="test")
    opp = svc.transition_opportunity(
        opp.id, OpportunityTransition(
            status="rejected", reason="not viable"),
        project_id=project.id, actor="test")
    _run_engine(session, project.id,
                {"opportunity_id": opp.id})
    d = _decisions(session, project.id)[0]
    assert d.decision == "reject"
    assert "lifecycle" in (d.prerequisites[0] if d.prerequisites else "")


def test_decision_reversal_flagged(session, project):
    opp = _opp(session, project.id)
    _validation(session, project.id, opp.id, quality=0.95)
    _feasibility(session, project.id, opp.id, score=0.95)
    _strategy(session, project.id)
    _run_engine(session, project.id, {"opportunity_id": opp.id})
    d1 = [d for d in _decisions(session, project.id)
          if d.opportunity_id == opp.id][0]
    assert d1.decision == "run_experiment"
    # New contradictory evidence → next run must escalate + flag.
    from sqlalchemy import update
    session.execute(update(ValidationAssessment).where(
        ValidationAssessment.opportunity_id == opp.id,
        ValidationAssessment.status == "active",
    ).values(status="superseded"))
    _validation(session, project.id, opp.id, quality=0.1,
                contradictions=3)
    _run_engine(session, project.id, {"opportunity_id": opp.id})
    rows = [d for d in _decisions(session, project.id)
            if d.opportunity_id == opp.id]
    active = [d for d in rows if d.status == "active"][0]
    assert active.decision == "escalate_review"
    assert active.requires_review is True
    assert any("superseded" in p for p in (active.prerequisites or []))
    assert session.scalar(select(func.count()).select_from(
        OpportunityDecision).where(
            OpportunityDecision.opportunity_id == opp.id)) == 2


def test_approval_is_user_separate(session, project):
    from app.intelligence.decisions import set_approval
    opp = _opp(session, project.id)
    _run_engine(session, project.id, {"opportunity_id": opp.id})
    d = _decisions(session, project.id)[0]
    assert d.approval_status == "pending"
    set_approval(session, d, "approved", actor="user1",
                 note="looks good")
    session.commit()
    assert d.approval_status == "approved"
    assert d.decided_by_user == "user1"
    assert d.user_note == "looks good"
    # System recommendation unchanged.
    assert d.metadata_json["system_recommendation"] is True
    with pytest.raises(ValueError):
        set_approval(session, d, "pending", actor="user1")


def test_cross_project_opportunity_rejected(session, project):
    other = Project(name="s137o-" + uuid.uuid4().hex[:8],
                    slug="s137o-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    foreign = _opp(session, other.id)
    run = _run(session, project.id,
               parameters={"opportunity_id": foreign.id})
    res = asyncio.run(__import__(
        "app.intelligence.decisions", fromlist=["run_decisions"]
    ).run_decisions(_sf(session), _settings(), run.id))
    assert res["status"] == "failed"
    assert "cross-project" in res["error"]
    assert _decisions(session, project.id) == []


def test_project_isolation(session, project):
    other = Project(name="s137i-" + uuid.uuid4().hex[:8],
                    slug="s137i-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    _opp(session, project.id)
    _run_engine(session, project.id)
    assert _decisions(session, other.id) == []


def test_missing_run_fails_honestly(session):
    from app.intelligence.decisions import (
        DecisionRunNotFound, run_decisions)
    with pytest.raises(DecisionRunNotFound):
        asyncio.run(run_decisions(
            _sf(session), _settings(), str(uuid.uuid4())))

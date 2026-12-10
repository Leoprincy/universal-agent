"""Stage 13.6 feasibility & risk intelligence tests."""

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
    FeasibilityAssessment,
    FeasibilityRun,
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
    p = Project(name="s136-" + uuid.uuid4().hex[:8],
                slug="s136-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p); session.commit(); session.refresh(p)
    yield p


def _run(session, project_id, parameters=None):
    r = FeasibilityRun(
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


def _opp(session, project_id):
    return OpportunityService(session).create_opportunity(
        OpportunityCreate(
            title="feas-" + uuid.uuid4().hex[:8],
            problem_statement="students cannot find same-day shifts",
            hypothesis="a mobile alert loop will lift applications",
            proposed_mechanism="push alerts", target_audience="students",
            category="acquisition"),
        project_id=project_id, actor="test")


def _validation(session, project_id, opportunity_id, outcome="validated",
                quality=0.8):
    vr = ValidationRun(
        id=str(uuid.uuid4()), project_id=project_id, status="completed",
        created_by="test")
    session.add(vr); session.flush()
    a = ValidationAssessment(
        id=str(uuid.uuid4()), project_id=project_id, run_id=vr.id,
        opportunity_id=opportunity_id, outcome=outcome, status="active",
        evidence_count=3, credible_count=3, fresh_count=3,
        independent_sources=3, duplicate_sources=0, contradictions=0,
        evidence_quality=quality)
    session.add(a); session.commit()
    return a


def _assessments(session, project_id):
    return session.scalars(select(FeasibilityAssessment).where(
        FeasibilityAssessment.project_id == project_id)).all()


def test_run_lifecycle_and_idempotency(session, project):
    from app.intelligence.feasibility import run_feasibility
    _opp(session, project.id)
    run = _run(session, project.id)
    res = asyncio.run(run_feasibility(_sf(session), _settings(), run.id))
    assert res["status"] == "completed"
    assert res["assessments_created"] >= 1
    n_before = len(_assessments(session, project.id))
    res2 = asyncio.run(run_feasibility(_sf(session), _settings(), run.id))
    assert res2.get("idempotent_replay")
    assert len(_assessments(session, project.id)) == n_before


def test_assessment_structure(session, project):
    from app.intelligence.feasibility import run_feasibility
    opp = _opp(session, project.id)
    _validation(session, project.id, opp.id)
    run = _run(session, project.id,
               parameters={"opportunity_id": opp.id})
    asyncio.run(run_feasibility(_sf(session), _settings(), run.id))
    a = _assessments(session, project.id)[0]
    assert a.opportunity_id == opp.id
    assert a.outcome in (
        "feasible", "feasible_with_conditions", "high_risk",
        "not_feasible", "insufficient_information")
    assert a.validation_assessment_id is not None
    assert set(a.dimensions.keys()) == {
        "technical", "operational", "commercial",
        "financial", "legal", "strategic"}
    for d in a.dimensions.values():
        assert d in ("low", "medium", "high", "unknown")
    # Risk register entries have deterministic severity.
    for r in a.risk_register or []:
        assert r["likelihood"] in ("low", "medium", "high")
        assert r["impact"] in ("low", "medium", "high")
        assert r["severity"] in ("low", "medium", "high")
    # Scenarios are qualitative-only; financial note present.
    assert set(a.scenarios.keys()) == {
        "conservative", "base", "optimistic"}
    assert "No verified financial data" in a.financial_data_note
    assert a.metadata_json["qualitative_scenarios_only"] is True


def test_no_validation_gives_insufficient_information(session, project):
    from app.intelligence.feasibility import run_feasibility
    opp = _opp(session, project.id)
    # No Stage 13.5 validation exists → cannot assess feasibility.
    run = _run(session, project.id,
               parameters={"opportunity_id": opp.id})
    asyncio.run(run_feasibility(_sf(session), _settings(), run.id))
    a = _assessments(session, project.id)[0]
    assert a.outcome == "insufficient_information"
    assert a.validation_assessment_id is None


def test_insufficient_evidence_validation_blocks(session, project):
    from app.intelligence.feasibility import run_feasibility
    opp = _opp(session, project.id)
    _validation(session, project.id, opp.id,
                outcome="insufficient_evidence", quality=0.0)
    run = _run(session, project.id,
               parameters={"opportunity_id": opp.id})
    asyncio.run(run_feasibility(_sf(session), _settings(), run.id))
    a = _assessments(session, project.id)[0]
    assert a.outcome == "insufficient_information"


def test_rejected_validation_gives_not_feasible(session, project):
    from app.intelligence.feasibility import run_feasibility
    opp = _opp(session, project.id)
    _validation(session, project.id, opp.id,
                outcome="rejected", quality=0.1)
    run = _run(session, project.id,
               parameters={"opportunity_id": opp.id})
    asyncio.run(run_feasibility(_sf(session), _settings(), run.id))
    a = _assessments(session, project.id)[0]
    assert a.outcome == "not_feasible"
    assert a.requires_review is True


def test_risk_severity_matrix_deterministic():
    from app.intelligence.feasibility import _sanitize_risks
    risks, missing = _sanitize_risks([
        {"title": "r1", "likelihood": "high", "impact": "high"},
        {"title": "r2", "likelihood": "low", "impact": "low"},
        {"title": "r3", "likelihood": "medium", "impact": "high"},
        {"title": "r4", "likelihood": "bogus", "impact": "low"},
        {"no_title": True},
    ])
    assert len(risks) == 4  # titleless entry dropped
    assert risks[0]["severity"] == "high"   # high×high
    assert risks[1]["severity"] == "low"    # low×low
    assert risks[2]["severity"] == "high"   # medium×high
    assert risks[3]["severity"] in ("low", "medium", "high")  # bogus→medium
    assert missing == 4  # none had mitigations


def test_scenarios_drop_financial_fields():
    from app.intelligence.feasibility import _sanitize_scenarios
    scenarios, dropped = _sanitize_scenarios({
        "conservative": {
            "description": "weak adoption",
            "revenue_forecast": 50000,          # must be dropped
            "cost_estimate_usd": 12000,         # must be dropped
            "key_assumptions": ["low reach"],
        },
        "base": "moderate success",
        # optimistic missing entirely
    })
    assert set(scenarios.keys()) == {
        "conservative", "base", "optimistic"}
    cons = scenarios["conservative"]
    assert "revenue_forecast" not in cons
    assert "cost_estimate_usd" not in cons
    assert cons["description"] == "weak adoption"
    assert scenarios["optimistic"]["description"].startswith("unknown")
    assert dropped >= 3


def test_cross_project_opportunity_rejected(session, project):
    from app.intelligence.feasibility import run_feasibility
    other = Project(name="s136o-" + uuid.uuid4().hex[:8],
                    slug="s136o-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    foreign = _opp(session, other.id)
    run = _run(session, project.id,
               parameters={"opportunity_id": foreign.id})
    res = asyncio.run(run_feasibility(_sf(session), _settings(), run.id))
    assert res["status"] == "failed"
    assert "cross-project" in res["error"]
    assert _assessments(session, project.id) == []


def test_project_isolation(session, project):
    from app.intelligence.feasibility import run_feasibility
    other = Project(name="s136i-" + uuid.uuid4().hex[:8],
                    slug="s136i-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    _opp(session, project.id)
    run = _run(session, project.id)
    asyncio.run(run_feasibility(_sf(session), _settings(), run.id))
    assert _assessments(session, other.id) == []


def test_assessment_history_superseded(session, project):
    from app.intelligence.feasibility import (
        list_assessments, run_feasibility)
    opp = _opp(session, project.id)
    _validation(session, project.id, opp.id)
    r1 = _run(session, project.id,
              parameters={"opportunity_id": opp.id})
    asyncio.run(run_feasibility(_sf(session), _settings(), r1.id))
    r2 = _run(session, project.id,
              parameters={"opportunity_id": opp.id})
    asyncio.run(run_feasibility(_sf(session), _settings(), r2.id))
    rows = _assessments(session, project.id)
    assert len(rows) == 2
    assert sorted(a.status for a in rows) == ["active", "superseded"]
    active, _ = list_assessments(
        session, project.id, status="active", opportunity_id=opp.id)
    assert len(active) == 1 and active[0].run_id == r2.id


def test_missing_run_fails_honestly(session):
    from app.intelligence.feasibility import (
        FeasibilityRunNotFound, run_feasibility)
    with pytest.raises(FeasibilityRunNotFound):
        asyncio.run(run_feasibility(
            _sf(session), _settings(), str(uuid.uuid4())))

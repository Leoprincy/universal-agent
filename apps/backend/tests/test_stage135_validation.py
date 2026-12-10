"""Stage 13.5 evidence & market validation tests."""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="no test db")

from app.database.models import (
    GrowthOpportunity,
    OpportunityResearchAssociation,
    Project,
    ResearchRecord,
    ValidationAssessment,
    ValidationRun,
)
from app.schemas.association import AssociationItem
from app.schemas.opportunity import OpportunityCreate
from app.services.opportunity import OpportunityService


@pytest.fixture
def session():
    eng = create_engine(TEST_DB)
    S = sessionmaker(bind=eng)
    s = S(); yield s; s.close(); eng.dispose()


@pytest.fixture
def project(session):
    p = Project(name="s135-" + uuid.uuid4().hex[:8],
                slug="s135-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p); session.commit(); session.refresh(p)
    yield p


def _run(session, project_id, parameters=None):
    r = ValidationRun(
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


def _opp(session, project_id, title=None):
    return OpportunityService(session).create_opportunity(
        OpportunityCreate(
            title=title or "opp-" + uuid.uuid4().hex[:8],
            problem_statement="students cannot find same-day shifts",
            hypothesis="a mobile alert loop will lift applications",
            proposed_mechanism="push alerts", target_audience="students",
            category="acquisition",
            metadata={"unsupported_assumptions":
                      ["students check alerts daily"]}),
        project_id=project_id, actor="test")


def _evidence(session, project_id, title=None, url=None,
              source_type="market_report", summary="market signal",
              age_days=10):
    rec = ResearchRecord(
        id=str(uuid.uuid4()), project_id=project_id,
        title=title or "ev-" + uuid.uuid4().hex[:6],
        source_type=source_type, source_url=url,
        source_name="src-" + uuid.uuid4().hex[:6],
        observation_summary=summary,
        collected_at=datetime.now(timezone.utc)
        - timedelta(days=age_days))
    session.add(rec); session.commit()
    return rec


def _link(session, project_id, opp_id, research_id):
    session.add(OpportunityResearchAssociation(
        opportunity_id=opp_id, research_id=research_id,
        project_id=project_id))
    session.commit()


def _assessments(session, project_id):
    return session.scalars(select(ValidationAssessment).where(
        ValidationAssessment.project_id == project_id)).all()


def test_run_lifecycle_and_idempotency(session, project):
    from app.intelligence.validation import run_validation
    _opp(session, project.id)
    run = _run(session, project.id)
    res = asyncio.run(run_validation(_sf(session), _settings(), run.id))
    assert res["status"] == "completed"
    assert res["assessments_created"] >= 1
    n_before = len(_assessments(session, project.id))
    res2 = asyncio.run(run_validation(_sf(session), _settings(), run.id))
    assert res2.get("idempotent_replay")
    assert len(_assessments(session, project.id)) == n_before


def test_assessment_fields_and_outcome(session, project):
    from app.intelligence.validation import run_validation
    opp = _opp(session, project.id)
    run = _run(session, project.id,
               parameters={"opportunity_id": opp.id})
    res = asyncio.run(run_validation(_sf(session), _settings(), run.id))
    assert res["opportunities_assessed"] == 1
    a = _assessments(session, project.id)[0]
    assert a.opportunity_id == opp.id
    assert a.outcome in (
        "validated", "partially_validated", "insufficient_evidence",
        "rejected", "needs_review")
    assert a.evidence_count == 0
    assert a.status == "active"
    # Hypothesis is always extracted as an unverified assumption.
    texts = [x["text"] for x in (a.assumptions or [])]
    assert any("Hypothesis:" in t for t in texts)
    assert all(x["status"] == "unverified" for x in a.assumptions)


def test_linked_evidence_improves_outcome(session, project):
    from app.intelligence.validation import run_validation
    opp = _opp(session, project.id)
    # Two independent, credible, fresh sources linked to the opportunity.
    for i in range(2):
        rec = _evidence(
            session, project.id, source_type="user_interview",
            url=f"https://example.com/interview-{i}",
            summary="students confirmed they want same-day shift alerts")
        _link(session, project.id, opp.id, rec.id)
    run = _run(session, project.id,
               parameters={"opportunity_id": opp.id})
    res = asyncio.run(run_validation(_sf(session), _settings(), run.id))
    a = _assessments(session, project.id)[0]
    assert a.evidence_count == 2
    assert a.credible_count == 2
    assert a.independent_sources == 2
    assert a.duplicate_sources == 0
    assert a.fresh_count == 2
    # quality = .45*1 + .25*1 + .30*1 = 1.0 → validated
    assert a.evidence_quality == 1.0
    assert a.outcome == "validated"
    assert res["outcomes"].get("validated") == 1


def test_no_linked_evidence_is_insufficient(session, project):
    from app.intelligence.validation import run_validation
    opp = _opp(session, project.id)
    # Project-level evidence exists but is NOT linked → still insufficient.
    _evidence(session, project.id)
    run = _run(session, project.id,
               parameters={"opportunity_id": opp.id})
    asyncio.run(run_validation(_sf(session), _settings(), run.id))
    a = _assessments(session, project.id)[0]
    assert a.evidence_count == 0
    assert a.outcome == "insufficient_evidence"
    assert "insufficient_evidence" in (
        a.metadata_json.get("note") or "")


def test_duplicate_sources_detected(session, project):
    from app.intelligence.validation import run_validation
    opp = _opp(session, project.id)
    url = "https://example.com/same-source"
    for i in range(2):
        rec = _evidence(session, project.id, url=url,
                        summary=f"dup source variant {i}")
        _link(session, project.id, opp.id, rec.id)
    run = _run(session, project.id,
               parameters={"opportunity_id": opp.id})
    asyncio.run(run_validation(_sf(session), _settings(), run.id))
    a = _assessments(session, project.id)[0]
    assert a.evidence_count == 2
    assert a.duplicate_sources == 1
    assert a.independent_sources == 1


def test_contradiction_triggers_review(session, project):
    from app.intelligence.validation import run_validation
    opp = _opp(session, project.id)
    rec = _evidence(
        session, project.id, source_type="analytics",
        url="https://example.com/churn-data",
        summary="analytics show negative feedback and churn after "
                "the first week — contradicts retention hypothesis")
    _link(session, project.id, opp.id, rec.id)
    run = _run(session, project.id,
               parameters={"opportunity_id": opp.id})
    asyncio.run(run_validation(_sf(session), _settings(), run.id))
    a = _assessments(session, project.id)[0]
    assert a.contradictions >= 1
    assert a.outcome == "needs_review"
    assert a.requires_review is True


def test_high_model_confidence_cannot_validate(session, project):
    """Outcome is evidence-driven; model confidence is ignored."""
    from app.intelligence.validation import _decide_outcome
    strong = {
        "evidence_count": 3, "credible_count": 3,
        "independent_sources": 3, "fresh_count": 3,
        "evidence_quality": 0.9, "contradictions": 0,
    }
    # Even if a model suggested 'validated' with high confidence, the
    # function has no confidence input — outcome derives from metrics.
    outcome, review = _decide_outcome(strong, "validated", False)
    assert outcome == "validated"
    # With zero evidence, no model suggestion can validate.
    weak = {**strong, "evidence_count": 0,
            "credible_count": 0, "independent_sources": 0,
            "fresh_count": 0, "evidence_quality": 0.0}
    outcome2, _ = _decide_outcome(weak, "validated", False)
    assert outcome2 == "insufficient_evidence"
    # Contradictions always force review regardless of metrics.
    contra = {**strong, "contradictions": 2}
    outcome3, review3 = _decide_outcome(contra, "validated", False)
    assert outcome3 == "needs_review" and review3 is True


def test_assessment_history_superseded(session, project):
    from app.intelligence.validation import (
        list_assessments, run_validation)
    opp = _opp(session, project.id)
    r1 = _run(session, project.id,
              parameters={"opportunity_id": opp.id})
    asyncio.run(run_validation(_sf(session), _settings(), r1.id))
    r2 = _run(session, project.id,
              parameters={"opportunity_id": opp.id})
    asyncio.run(run_validation(_sf(session), _settings(), r2.id))
    rows = _assessments(session, project.id)
    assert len(rows) == 2, "history preserved, not overwritten"
    statuses = sorted(a.status for a in rows)
    assert statuses == ["active", "superseded"]
    active, _ = list_assessments(
        session, project.id, status="active",
        opportunity_id=opp.id)
    assert len(active) == 1 and active[0].run_id == r2.id


def test_cross_project_opportunity_rejected(session, project):
    from app.intelligence.validation import run_validation
    other = Project(name="s135o-" + uuid.uuid4().hex[:8],
                    slug="s135o-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    foreign = _opp(session, other.id)
    run = _run(session, project.id,
               parameters={"opportunity_id": foreign.id})
    res = asyncio.run(run_validation(_sf(session), _settings(), run.id))
    assert res["status"] == "failed"
    assert "cross-project" in res["error"]
    assert _assessments(session, project.id) == []


def test_project_isolation(session, project):
    from app.intelligence.validation import run_validation
    other = Project(name="s135i-" + uuid.uuid4().hex[:8],
                    slug="s135i-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    _opp(session, project.id)
    run = _run(session, project.id)
    asyncio.run(run_validation(_sf(session), _settings(), run.id))
    assert _assessments(session, other.id) == []
    assert session.scalar(select(func.count()).select_from(
        ValidationRun).where(
            ValidationRun.project_id == other.id)) == 0


def test_missing_run_fails_honestly(session):
    from app.intelligence.validation import (
        ValidationRunNotFound, run_validation)
    with pytest.raises(ValidationRunNotFound):
        asyncio.run(run_validation(
            _sf(session), _settings(), str(uuid.uuid4())))

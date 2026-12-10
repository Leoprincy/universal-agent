"""Stage 13.3 constraint & loophole discovery tests."""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="no test db")

from app.database.models import (
    BusinessConstraint,
    ConstraintDiscoveryRun,
    GrowthOpportunity,
    Project,
    ResearchRecord,
)


@pytest.fixture
def session():
    eng = create_engine(TEST_DB)
    S = sessionmaker(bind=eng)
    s = S(); yield s; s.close(); eng.dispose()


@pytest.fixture
def project(session):
    p = Project(name="s133-" + uuid.uuid4().hex[:8],
                slug="s133-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p); session.commit(); session.refresh(p)
    yield p


def _run(session, project_id):
    r = ConstraintDiscoveryRun(
        id=str(uuid.uuid4()), project_id=project_id, status="pending",
        created_by="test")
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


def _evidence(session, project_id):
    rec = ResearchRecord(
        id=str(uuid.uuid4()), project_id=project_id,
        title="evidence-" + uuid.uuid4().hex[:6],
        source_type="market_report",
        observation_summary="regulatory signal",
        collected_at=datetime.now(timezone.utc))
    session.add(rec); session.commit()
    return rec


def _constraints(session, project_id):
    return session.scalars(select(BusinessConstraint).where(
        BusinessConstraint.project_id == project_id)).all()


def test_run_lifecycle_and_idempotency(session, project):
    from app.intelligence.constraint_discovery import run_constraint_discovery
    run = _run(session, project.id)
    res = asyncio.run(run_constraint_discovery(
        _sf(session), _settings(), run.id))
    assert res["status"] in ("completed", "partially_completed")
    session.expire_all()
    r2 = session.get(ConstraintDiscoveryRun, run.id)
    assert r2.status in ("completed", "partially_completed")
    n_before = len(_constraints(session, project.id))
    res2 = asyncio.run(run_constraint_discovery(
        _sf(session), _settings(), run.id))
    assert res2.get("idempotent_replay")
    assert len(_constraints(session, project.id)) == n_before


def test_constraints_created_with_provenance(session, project):
    from app.intelligence.constraint_discovery import run_constraint_discovery
    _evidence(session, project.id)
    run = _run(session, project.id)
    asyncio.run(run_constraint_discovery(_sf(session), _settings(), run.id))
    cs = _constraints(session, project.id)
    assert len(cs) >= 1
    for c in cs:
        assert c.run_id == run.id
        assert c.constraint_type in (
            "regulatory", "licensing", "platform_policy",
            "contractual", "geographic", "operational", "commercial")
        assert c.severity in ("low", "medium", "high", "critical")
        assert c.exemption_type in (
            "none", "verified_exception", "documented_exemption",
            "alternative_pathway", "unverified_interpretation")
        # Simulated sources carry no fabricated URL.
        assert c.metadata_json["simulated"] is True
        assert "legal_notice" in c.metadata_json


def test_unverified_exemption_flagged_for_review(session, project):
    from app.intelligence.constraint_discovery import run_constraint_discovery
    _evidence(session, project.id)
    run = _run(session, project.id)
    asyncio.run(run_constraint_discovery(_sf(session), _settings(), run.id))
    cs = _constraints(session, project.id)
    unverified = [c for c in cs
                  if c.exemption_type == "unverified_interpretation"]
    assert unverified, "expected at least one unverified interpretation"
    for c in unverified:
        assert c.requires_professional_review is True
        assert c.status == "needs_review"


def test_dedup_repeat_run(session, project):
    from app.intelligence.constraint_discovery import run_constraint_discovery
    _evidence(session, project.id)
    r1 = _run(session, project.id)
    asyncio.run(run_constraint_discovery(_sf(session), _settings(), r1.id))
    n1 = len(_constraints(session, project.id))
    r2 = _run(session, project.id)
    asyncio.run(run_constraint_discovery(_sf(session), _settings(), r2.id))
    n2 = len(_constraints(session, project.id))
    assert n2 <= n1


def test_project_isolation(session, project):
    from app.intelligence.constraint_discovery import run_constraint_discovery
    other = Project(name="s133o-" + uuid.uuid4().hex[:8],
                    slug="s133o-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    _evidence(session, project.id)
    run = _run(session, project.id)
    asyncio.run(run_constraint_discovery(_sf(session), _settings(), run.id))
    assert _constraints(session, other.id) == []
    assert run.project_id == project.id


def test_missing_run_fails_honestly(session):
    from app.intelligence.constraint_discovery import (
        ConstraintRunNotFound, run_constraint_discovery)
    with pytest.raises(ConstraintRunNotFound):
        asyncio.run(run_constraint_discovery(
            _sf(session), _settings(), str(uuid.uuid4())))


def test_no_evidence_suppresses_simulated_output(session, project):
    from app.intelligence.constraint_discovery import run_constraint_discovery
    run = _run(session, project.id)
    res = asyncio.run(run_constraint_discovery(
        _sf(session), _settings(), run.id))
    assert res["constraints_created"] == 0
    assert "insufficient_evidence" in (res.get("note") or "")
    assert _constraints(session, project.id) == []


def test_status_filter_and_review_flag(session, project):
    """review_only filtering via service-level query semantics."""
    from app.intelligence.constraint_discovery import run_constraint_discovery
    _evidence(session, project.id)
    run = _run(session, project.id)
    asyncio.run(run_constraint_discovery(_sf(session), _settings(), run.id))
    review = session.scalars(select(BusinessConstraint).where(
        BusinessConstraint.project_id == project.id,
        BusinessConstraint.requires_professional_review.is_(True))).all()
    assert len(review) >= 1

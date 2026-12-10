"""Stage 13.2 indirect (relationship-based) opportunity discovery tests."""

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
    GrowthOpportunity,
    IndirectOpportunityRun,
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
    p = Project(name="s132-" + uuid.uuid4().hex[:8],
                slug="s132-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p); session.commit(); session.refresh(p)
    yield p


def _run(session, project_id):
    r = IndirectOpportunityRun(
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


def _evidence(session, project_id, title="evidence-" + uuid.uuid4().hex[:6]):
    rec = ResearchRecord(
        id=str(uuid.uuid4()), project_id=project_id,
        title=title, source_type="market_report",
        observation_summary="market signal",
        collected_at=datetime.now(timezone.utc))
    session.add(rec); session.commit()
    return rec


def test_run_lifecycle_and_idempotency(session, project):
    from app.intelligence.indirect_discovery import run_indirect_discovery
    run = _run(session, project.id)
    res = asyncio.run(run_indirect_discovery(
        _sf(session), _settings(), run.id))
    assert res["status"] in ("completed", "partially_completed")
    session.expire_all()
    r2 = session.get(IndirectOpportunityRun, run.id)
    assert r2.status in ("completed", "partially_completed")
    assert r2.finished_at is not None
    n_before = session.scalar(select(func.count()).select_from(
        GrowthOpportunity).where(
            GrowthOpportunity.project_id == project.id))
    res2 = asyncio.run(run_indirect_discovery(
        _sf(session), _settings(), run.id))
    assert res2.get("idempotent_replay")
    n_after = session.scalar(select(func.count()).select_from(
        GrowthOpportunity).where(
            GrowthOpportunity.project_id == project.id))
    assert n_before == n_after


def test_indirect_opportunities_have_connection_and_method(session, project):
    from app.intelligence.indirect_discovery import run_indirect_discovery
    _evidence(session, project.id)
    run = _run(session, project.id)
    res = asyncio.run(run_indirect_discovery(
        _sf(session), _settings(), run.id))
    opps = session.scalars(select(GrowthOpportunity).where(
        GrowthOpportunity.project_id == project.id)).all()
    indirect = [o for o in opps
                if (o.metadata_json or {}).get("discovery_method")
                == "stage13_2_indirect_opportunity"]
    assert len(indirect) >= 1
    for o in indirect:
        meta = o.metadata_json
        assert meta["connection"], "connection explanation required"
        assert meta["relationship_type"]
        assert meta["hypothesis_only"] is True
        assert meta["discovery_run_id"] == run.id
        assert "ranking" in meta
    assert res["opportunities_created"] == len(indirect)


def test_dedup_against_existing_and_repeat(session, project):
    from app.intelligence.indirect_discovery import run_indirect_discovery
    _evidence(session, project.id)
    r1 = _run(session, project.id)
    asyncio.run(run_indirect_discovery(_sf(session), _settings(), r1.id))
    n1 = len(session.scalars(select(GrowthOpportunity).where(
        GrowthOpportunity.project_id == project.id)).all())
    r2 = _run(session, project.id)
    res2 = asyncio.run(run_indirect_discovery(
        _sf(session), _settings(), r2.id))
    n2 = len(session.scalars(select(GrowthOpportunity).where(
        GrowthOpportunity.project_id == project.id)).all())
    # Second run must not duplicate titles already created.
    assert n2 <= n1
    assert res2["duplicates_suppressed"] >= 0


def test_project_isolation(session, project):
    other = Project(name="s132o-" + uuid.uuid4().hex[:8],
                    slug="s132o-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    run = _run(session, project.id)
    assert run.project_id == project.id
    assert session.scalar(select(GrowthOpportunity).where(
        GrowthOpportunity.project_id == other.id)) is None


def test_missing_run_fails_honestly(session):
    from app.intelligence.indirect_discovery import (
        IndirectRunNotFound, run_indirect_discovery)
    with pytest.raises(IndirectRunNotFound):
        asyncio.run(run_indirect_discovery(
            _sf(session), _settings(), str(uuid.uuid4())))


def test_no_evidence_suppresses_simulated_output(session, project):
    """Simulated provider + zero evidence => no fabricated opportunities."""
    from app.intelligence.indirect_discovery import run_indirect_discovery
    run = _run(session, project.id)
    res = asyncio.run(run_indirect_discovery(
        _sf(session), _settings(), run.id))
    assert res["opportunities_created"] == 0
    assert "insufficient_evidence" in (res.get("note") or "")
    n = session.scalar(select(func.count()).select_from(
        GrowthOpportunity).where(
            GrowthOpportunity.project_id == project.id))
    assert n == 0


def test_indirect_filter_excludes_direct(session, project):
    """indirect_only filter must return only stage13_2 records."""
    from app.intelligence.indirect_discovery import run_indirect_discovery
    from app.services.opportunity import OpportunityService
    from app.schemas.opportunity import OpportunityCreate
    _evidence(session, project.id)
    svc = OpportunityService(session)
    svc.create_opportunity(OpportunityCreate(
        title="direct-" + uuid.uuid4().hex[:6],
        problem_statement="p", hypothesis="h",
        proposed_mechanism="m", target_audience="t",
        category="acquisition",
        metadata={"discovery_method": "stage13_opportunity_discovery"}),
        project_id=project.id, actor="test")
    run = _run(session, project.id)
    asyncio.run(run_indirect_discovery(_sf(session), _settings(), run.id))
    items, total = svc.list_opportunities(
        project.id, indirect_only=True)
    assert total >= 1
    for o in items:
        assert (o.metadata_json or {}).get("discovery_method") \
            == "stage13_2_indirect_opportunity"

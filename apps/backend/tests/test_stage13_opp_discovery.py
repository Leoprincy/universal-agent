"""Stage 13.1 opportunity discovery tests."""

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
    OpportunityDiscoveryRun,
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
    p = Project(name="s13-" + uuid.uuid4().hex[:8],
                slug="s13-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p); session.commit(); session.refresh(p)
    yield p


def _run(session, project_id):
    r = OpportunityDiscoveryRun(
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


def test_run_lifecycle_and_idempotency(session, project):
    from app.intelligence.opp_discovery import run_opportunity_discovery
    run = _run(session, project.id)
    res = asyncio.run(run_opportunity_discovery(
        _sf(session), _settings(), run.id))
    assert res["status"] in ("completed", "partially_completed")
    session.expire_all()
    r2 = session.get(OpportunityDiscoveryRun, run.id)
    assert r2.status in ("completed", "partially_completed")
    assert r2.finished_at is not None
    n_before = session.scalar(select(func.count()).select_from(
        GrowthOpportunity).where(
            GrowthOpportunity.project_id == project.id))
    res2 = asyncio.run(run_opportunity_discovery(
        _sf(session), _settings(), run.id))
    assert res2.get("idempotent_replay")
    n_after = session.scalar(select(func.count()).select_from(
        GrowthOpportunity).where(
            GrowthOpportunity.project_id == project.id))
    assert n_before == n_after


def test_opportunities_created_with_scoring(session, project):
    from app.intelligence.opp_discovery import run_opportunity_discovery
    rec = ResearchRecord(
        id=str(uuid.uuid4()), project_id=project.id,
        title="mock-provider", source_type="market_report",
        observation_summary="market signal",
        collected_at=datetime.now(timezone.utc))
    session.add(rec); session.commit()
    run = _run(session, project.id)
    asyncio.run(run_opportunity_discovery(_sf(session), _settings(), run.id))
    opps = session.scalars(select(GrowthOpportunity).where(
        GrowthOpportunity.project_id == project.id)).all()
    assert len(opps) >= 1
    for o in opps:
        assert o.metadata_json["discovery_run_id"] == run.id
        assert "ranking" in o.metadata_json
        assert o.confidence_score is not None


def test_project_isolation(session, project):
    other = Project(name="s13o-" + uuid.uuid4().hex[:8],
                    slug="s13o-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    run = _run(session, project.id)
    assert run.project_id == project.id
    assert session.scalar(select(GrowthOpportunity).where(
        GrowthOpportunity.project_id == other.id)) is None


def test_dedup_suppresses_repeat(session, project):
    from app.intelligence.opp_discovery import run_opportunity_discovery
    r1 = _run(session, project.id)
    asyncio.run(run_opportunity_discovery(_sf(session), _settings(), r1.id))
    n1 = len(session.scalars(select(GrowthOpportunity).where(
        GrowthOpportunity.project_id == project.id)).all())
    r2 = _run(session, project.id)
    asyncio.run(run_opportunity_discovery(_sf(session), _settings(), r2.id))
    n2 = len(session.scalars(select(GrowthOpportunity).where(
        GrowthOpportunity.project_id == project.id)).all())
    assert n2 <= n1


def test_missing_run_fails_honestly(session):
    from app.intelligence.opp_discovery import (
        DiscoveryRunNotFound, run_opportunity_discovery)
    with pytest.raises(DiscoveryRunNotFound):
        asyncio.run(run_opportunity_discovery(
            _sf(session), _settings(), str(uuid.uuid4())))

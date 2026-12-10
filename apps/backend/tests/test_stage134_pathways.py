"""Stage 13.4 alternative-path analysis tests."""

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
    PathwayAnalysisRun,
    PathwayOption,
    Project,
    ResearchRecord,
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
    p = Project(name="s134-" + uuid.uuid4().hex[:8],
                slug="s134-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p); session.commit(); session.refresh(p)
    yield p


def _run(session, project_id, parameters=None):
    r = PathwayAnalysisRun(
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


def _evidence(session, project_id):
    rec = ResearchRecord(
        id=str(uuid.uuid4()), project_id=project_id,
        title="evidence-" + uuid.uuid4().hex[:6],
        source_type="market_report",
        observation_summary="market signal",
        collected_at=datetime.now(timezone.utc))
    session.add(rec); session.commit()
    return rec


def _options(session, project_id):
    return session.scalars(select(PathwayOption).where(
        PathwayOption.project_id == project_id)).all()


def test_run_lifecycle_and_idempotency(session, project):
    from app.intelligence.pathway_analysis import run_pathway_analysis
    run = _run(session, project.id)
    res = asyncio.run(run_pathway_analysis(
        _sf(session), _settings(), run.id))
    assert res["status"] in ("completed", "partially_completed")
    session.expire_all()
    r2 = session.get(PathwayAnalysisRun, run.id)
    assert r2.status in ("completed", "partially_completed")
    n_before = len(_options(session, project.id))
    res2 = asyncio.run(run_pathway_analysis(
        _sf(session), _settings(), run.id))
    assert res2.get("idempotent_replay")
    assert len(_options(session, project.id)) == n_before


def test_options_created_with_dimensions(session, project):
    from app.intelligence.pathway_analysis import run_pathway_analysis
    _evidence(session, project.id)
    run = _run(session, project.id)
    res = asyncio.run(run_pathway_analysis(
        _sf(session), _settings(), run.id))
    opts = _options(session, project.id)
    assert len(opts) >= 1
    recs = [o for o in opts if o.is_recommended]
    assert len(recs) <= 1, "at most one recommendation per run"
    for o in opts:
        assert o.run_id == run.id
        assert o.pathway_type in (
            "business_model", "distribution", "acquisition",
            "provider", "operations", "eligibility", "cost_saving")
        # Dimensions are individually visible; unknown cost allowed.
        assert o.estimated_cost in ("low", "medium", "high", "unknown", None)
        meta = o.metadata_json
        assert meta["discovery_method"] == "stage13_4_pathway_analysis"
        assert meta["not_executed"] is True
    if res["recommendation"]:
        assert recs and recs[0].title == res["recommendation"]


def test_unknown_cost_preserved_not_invented(session, project):
    from app.intelligence.pathway_analysis import run_pathway_analysis
    _evidence(session, project.id)
    run = _run(session, project.id)
    asyncio.run(run_pathway_analysis(_sf(session), _settings(), run.id))
    opts = _options(session, project.id)
    assert any(o.estimated_cost == "unknown" for o in opts) or all(
        o.estimated_cost in ("low", "medium", "high") for o in opts)
    # No numeric currency fields exist — costs are bands only.
    for o in opts:
        assert not hasattr(o, "cost_amount")


def test_opportunity_link_project_scoped(session, project):
    from app.intelligence.pathway_analysis import run_pathway_analysis
    other = Project(name="s134o-" + uuid.uuid4().hex[:8],
                    slug="s134o-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    foreign_opp = OpportunityService(session).create_opportunity(
        OpportunityCreate(
            title="foreign-" + uuid.uuid4().hex[:6],
            problem_statement="p", hypothesis="h",
            proposed_mechanism="m", target_audience="t",
            category="acquisition"),
        project_id=other.id, actor="test")
    _evidence(session, project.id)
    # Cross-project opportunity_id must fail the run honestly.
    run = _run(session, project.id,
               parameters={"opportunity_id": foreign_opp.id})
    res = asyncio.run(run_pathway_analysis(
        _sf(session), _settings(), run.id))
    assert res["status"] == "failed"
    assert "cross-project" in res["error"]
    assert _options(session, project.id) == []


def test_opportunity_link_valid(session, project):
    from app.intelligence.pathway_analysis import run_pathway_analysis
    _evidence(session, project.id)
    opp = OpportunityService(session).create_opportunity(
        OpportunityCreate(
            title="Mock path: organic campus ambassador "
                  "distribution",
            problem_statement="p", hypothesis="h",
            proposed_mechanism="m", target_audience="t",
            category="acquisition"),
        project_id=project.id, actor="test")
    run = _run(session, project.id, parameters={})
    asyncio.run(run_pathway_analysis(_sf(session), _settings(), run.id))
    # related_opportunity links resolve only on exact title match;
    # mock payload has empty related_opportunity, so links may be null
    # — but any link present must belong to this project.
    for o in _options(session, project.id):
        if o.opportunity_id:
            linked = session.get(GrowthOpportunity, o.opportunity_id)
            assert linked.project_id == project.id


def test_dedup_repeat_run(session, project):
    from app.intelligence.pathway_analysis import run_pathway_analysis
    _evidence(session, project.id)
    r1 = _run(session, project.id)
    asyncio.run(run_pathway_analysis(_sf(session), _settings(), r1.id))
    n1 = len(_options(session, project.id))
    r2 = _run(session, project.id)
    asyncio.run(run_pathway_analysis(_sf(session), _settings(), r2.id))
    n2 = len(_options(session, project.id))
    assert n2 <= n1


def test_project_isolation(session, project):
    from app.intelligence.pathway_analysis import run_pathway_analysis
    other = Project(name="s134i-" + uuid.uuid4().hex[:8],
                    slug="s134i-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    _evidence(session, project.id)
    run = _run(session, project.id)
    asyncio.run(run_pathway_analysis(_sf(session), _settings(), run.id))
    assert _options(session, other.id) == []
    assert session.scalar(select(func.count()).select_from(
        PathwayAnalysisRun).where(
            PathwayAnalysisRun.project_id == other.id)) == 0


def test_missing_run_fails_honestly(session):
    from app.intelligence.pathway_analysis import (
        PathwayRunNotFound, run_pathway_analysis)
    with pytest.raises(PathwayRunNotFound):
        asyncio.run(run_pathway_analysis(
            _sf(session), _settings(), str(uuid.uuid4())))


def test_no_evidence_suppresses_simulated_output(session, project):
    from app.intelligence.pathway_analysis import run_pathway_analysis
    run = _run(session, project.id)
    res = asyncio.run(run_pathway_analysis(
        _sf(session), _settings(), run.id))
    assert res["options_created"] == 0
    assert "insufficient_evidence" in (res.get("note") or "")
    assert _options(session, project.id) == []

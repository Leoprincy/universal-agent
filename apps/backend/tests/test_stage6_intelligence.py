"""Stage 6 tests: intelligence providers, contracts, autonomy gating,
orchestrator workflows, provenance, budgets, cancellation, API surface."""

from __future__ import annotations

import asyncio
import json

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError, UnprocessableEntityError
from app.database.models import (
    Base,
    GrowthOpportunity,
    GrowthStrategy,
    IntelligenceRun,
    IntelligenceRunStep,
    Job,
    KnowledgeItem,
    Project,
)
from app.intelligence import autonomy
from app.intelligence.contracts import FindingsBatch, OpportunitiesBatch, StrategyDraft
from app.intelligence.orchestrator import run_intelligence
from app.intelligence.providers import (
    MockProvider,
    ModelProviderError,
    ModelResponse,
    get_provider,
)
from app.intelligence.service import IntelligenceService
from app.jobs.queue import UnavailableJobQueue
from app.main import create_app
from app.schemas.project import ProjectCreate
from app.services.job import JobService
from app.services.project import ProjectService


def _settings(**kw) -> Settings:
    base = dict(
        _env_file=None, environment="test", api_key="k",
        database_url=None, redis_url=None, model_provider="mock",
    )
    base.update(kw)
    return Settings(**base)


class FakeQueue:
    def __init__(self):
        self.pushed = []

    async def push(self, job_id):
        self.pushed.append(job_id)

    async def pop(self, timeout=None):
        return self.pushed.pop(0) if self.pushed else None

    async def depth(self):
        return len(self.pushed)


@pytest.fixture
def sf():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys = ON;")
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    s = factory()
    project = ProjectService(s).create_project(ProjectCreate(
        name="Frenvi", description="Android app for part-time jobs",
        target_audience="University students",
    ))
    s.close()
    yield factory, project.id
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys = OFF;")
        Base.metadata.drop_all(bind=conn)


def _svc(session, settings=None):
    return IntelligenceService(
        session, queue=FakeQueue(), settings=settings or _settings()
    )


def _mk_run(sf, pid, level=1, **kw):
    s = sf()
    try:
        return asyncio.run(_svc(s).create_run(
            pid, objective=kw.pop("objective", "Grow weekly active users"),
            autonomy_level=level, actor="tester", **kw,
        ))
    finally:
        s.close()


# ── providers ────────────────────────────────────────────────────────────


def test_mock_provider_deterministic_and_simulated():
    p = MockProvider()
    r1 = asyncio.run(p.complete(task="research_synthesis", system="s", user="u"))
    r2 = asyncio.run(p.complete(task="research_synthesis", system="s", user="u"))
    assert r1.text == r2.text
    assert r1.simulated is True
    assert r1.provider == "mock"
    assert json.loads(r1.text)["findings"]


def test_get_provider_mock_default():
    assert isinstance(get_provider(_settings()), MockProvider)


def test_get_provider_ollama_requires_config():
    # Explicitly set ollama_model to None to test the error case
    with pytest.raises(ModelProviderError):
        get_provider(_settings(model_provider="ollama", ollama_model=None))


def test_get_provider_unknown_rejected():
    from types import SimpleNamespace
    fake = SimpleNamespace(model_provider="bogus")
    with pytest.raises(ModelProviderError):
        get_provider(fake)


class _BadProvider:
    name = "bad"

    async def complete(self, *, task, system, user, max_tokens=2048,
                           timeout=None):
        return ModelResponse(text="not json at all", provider="bad",
                             model="bad-1", simulated=False)


class _FailingProvider:
    name = "failing"

    async def complete(self, *, task, system, user, max_tokens=2048,
                           timeout=None):
        raise ModelProviderError("provider down")


def _patch_provider(monkeypatch, provider):
    import app.intelligence.orchestrator as orch
    monkeypatch.setattr(orch, "get_provider", lambda settings: provider)


# ── autonomy ─────────────────────────────────────────────────────────────


def test_autonomy_levels_gate_steps():
    assert autonomy.steps_for_level(0) == ["context", "research", "synthesis"]
    assert autonomy.steps_for_level(1)[-1] == "opportunities"
    assert autonomy.steps_for_level(2)[-1] == "strategy"
    assert "strategy" not in autonomy.steps_for_level(1)


def test_autonomy_reserved_levels_rejected():
    for lvl in (3, 4):
        with pytest.raises(autonomy.AutonomyError):
            autonomy.validate_level(lvl, cap=4)


def test_autonomy_cap_enforced():
    with pytest.raises(autonomy.AutonomyError):
        autonomy.validate_level(2, cap=1)


# ── orchestrator end-to-end (mock provider) ──────────────────────────────


def test_run_level1_produces_findings_and_opportunities(sf):
    factory, pid = sf
    run = _mk_run(factory, pid, level=1)
    assert run.status == "queued"
    assert run.provider == "mock"
    assert run.job_id is not None

    result = asyncio.run(run_intelligence(factory, _settings(), run.id))
    assert result["findings"] >= 1
    assert result["opportunities"]["created"] >= 1

    s = factory()
    try:
        r = s.get(IntelligenceRun, run.id)
        assert r.status == "succeeded"
        assert r.model_calls_used >= 2  # synthesis + opportunities
        steps = s.scalars(select(IntelligenceRunStep).where(
            IntelligenceRunStep.run_id == run.id
        ).order_by(IntelligenceRunStep.seq)).all()
        names = [st.step for st in steps]
        assert names == ["context", "research", "synthesis", "opportunities"]
        assert all(st.status == "succeeded" for st in steps)
        knowledge = s.scalars(select(KnowledgeItem).where(
            KnowledgeItem.run_id == run.id)).all()
        provs = {k.provenance for k in knowledge}
        assert "mock_simulated" in provs
        assert "verified" not in provs  # model output is never "verified"
        assert any(k.kind == "product_context" for k in knowledge)
        assert any(k.kind == "opportunity" for k in knowledge)
        opps = s.scalars(select(GrowthOpportunity).where(
            GrowthOpportunity.project_id == pid)).all()
        assert len(opps) >= 1
        meta = opps[0].metadata_json or {}
        assert meta.get("simulated") is True
        assert meta.get("intelligence_run_id") == run.id
        assert meta.get("validation_method")
    finally:
        s.close()


def test_run_level2_produces_strategy(sf):
    factory, pid = sf
    run = _mk_run(factory, pid, level=2)
    result = asyncio.run(run_intelligence(factory, _settings(), run.id))
    assert "strategy_id" in result
    s = factory()
    try:
        strats = s.scalars(select(GrowthStrategy).where(
            GrowthStrategy.project_id == pid)).all()
        assert len(strats) == 1
        meta = strats[0].metadata_json or {}
        assert meta.get("requires_human_approval") is True
        assert meta.get("simulated") is True
        assert meta.get("kpis")
        steps = s.scalars(select(IntelligenceRunStep).where(
            IntelligenceRunStep.run_id == run.id)).all()
        assert any(st.step == "strategy" for st in steps)
    finally:
        s.close()


def test_run_level0_no_opportunities(sf):
    factory, pid = sf
    run = _mk_run(factory, pid, level=0)
    asyncio.run(run_intelligence(factory, _settings(), run.id))
    s = factory()
    try:
        r = s.get(IntelligenceRun, run.id)
        assert r.status == "succeeded"
        steps = s.scalars(select(IntelligenceRunStep).where(
            IntelligenceRunStep.run_id == run.id)).all()
        assert [st.step for st in steps] == [
            "context", "research", "synthesis"]
        assert s.scalar(select(GrowthOpportunity).where(
            GrowthOpportunity.project_id == pid)) is None
    finally:
        s.close()


def test_run_budget_exhaustion_fails_safely(sf, monkeypatch):
    factory, pid = sf
    run = _mk_run(factory, pid, level=2, max_model_calls=1)
    with pytest.raises(Exception):
        asyncio.run(run_intelligence(factory, _settings(), run.id))
    s = factory()
    try:
        r = s.get(IntelligenceRun, run.id)
        assert r.status == "failed"
        assert "budget" in (r.error or "").lower()
        # no partial opportunities/strategies beyond budget
    finally:
        s.close()


def test_run_malformed_model_output_fails(sf, monkeypatch):
    factory, pid = sf
    run = _mk_run(factory, pid, level=1)
    _patch_provider(monkeypatch, _BadProvider())
    with pytest.raises(Exception):
        asyncio.run(run_intelligence(factory, _settings(), run.id))
    s = factory()
    try:
        r = s.get(IntelligenceRun, run.id)
        assert r.status == "failed"
        assert "schema" in (r.error or "") or "JSON" in (r.error or "")
    finally:
        s.close()


def test_run_provider_unavailable_fails(sf, monkeypatch):
    factory, pid = sf
    run = _mk_run(factory, pid, level=1)
    _patch_provider(monkeypatch, _FailingProvider())
    with pytest.raises(Exception):
        asyncio.run(run_intelligence(factory, _settings(), run.id))
    s = factory()
    try:
        assert s.get(IntelligenceRun, run.id).status == "failed"
    finally:
        s.close()


def test_run_idempotent_succeeded(sf):
    factory, pid = sf
    run = _mk_run(factory, pid, level=0)
    asyncio.run(run_intelligence(factory, _settings(), run.id))
    again = asyncio.run(run_intelligence(factory, _settings(), run.id))
    assert again.get("skipped") == "already succeeded"


def test_cancelled_run_not_executed(sf):
    factory, pid = sf
    run = _mk_run(factory, pid, level=1)
    s = factory()
    try:
        r = s.get(IntelligenceRun, run.id)
        r.status = "cancelled"
        s.commit()
    finally:
        s.close()
    result = asyncio.run(run_intelligence(factory, _settings(), run.id))
    assert result.get("skipped") == "cancelled"


def test_source_url_fetch_failure_isolated(sf, monkeypatch):
    """A failing source must not kill the run; it is recorded as a source
    with an error and synthesis proceeds on remaining context."""
    factory, pid = sf
    run = _mk_run(factory, pid, level=1,
                  source_urls=["http://127.0.0.1:1/unreachable"])
    result = asyncio.run(run_intelligence(factory, _settings(), run.id))
    assert result["findings"] >= 1
    s = factory()
    try:
        r = s.get(IntelligenceRun, run.id)
        assert r.status == "succeeded"
    finally:
        s.close()


# ── service / API ────────────────────────────────────────────────────────


def test_create_run_rejects_reserved_level(sf):
    factory, pid = sf
    s = factory()
    try:
        with pytest.raises(UnprocessableEntityError):
            asyncio.run(_svc(s).create_run(pid, "objective here", 3, actor="t"))
    finally:
        s.close()


def test_create_run_rejects_over_cap(sf):
    factory, pid = sf
    s = factory()
    try:
        with pytest.raises(UnprocessableEntityError):
            asyncio.run(_svc(s, _settings(max_autonomy_level=0)).create_run(
                pid, "objective here", 1, actor="t"))
    finally:
        s.close()


def test_cancel_queued_run(sf):
    factory, pid = sf
    run = _mk_run(factory, pid, level=1)
    s = factory()
    try:
        svc = _svc(s)
        cancelled = svc.cancel_run(pid, run.id, actor="tester")
        assert cancelled.status == "cancelled"
        job = s.get(Job, cancelled.job_id)
        assert job.status == "cancelled"
        # Duplicate cancellation is idempotent (returns the run unchanged);
        # only terminal succeeded/failed/timed_out states conflict.
        again = svc.cancel_run(pid, run.id, actor="tester")
        assert again.status == "cancelled"
    finally:
        s.close()


def test_knowledge_dedupe_on_retry(sf):
    factory, pid = sf
    run = _mk_run(factory, pid, level=0)
    asyncio.run(run_intelligence(factory, _settings(), run.id))
    s = factory()
    try:
        items = s.scalars(select(KnowledgeItem).where(
            KnowledgeItem.run_id == run.id)).all()
        titles = [k.title for k in items]
        assert len(titles) == len(set(titles))
    finally:
        s.close()


# ── API surface ──────────────────────────────────────────────────────────


@pytest.fixture
def test_app():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys = ON;")
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app = create_app(_settings())
    app.dependency_overrides[
        __import__("app.api.dependencies", fromlist=["x"]).get_db_session
    ] = override_db
    yield app, session_factory
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys = OFF;")
        Base.metadata.drop_all(bind=conn)


async def _client(app):
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test",
        headers={"X-API-Key": "k"},
    )


def test_intelligence_api_lifecycle(test_app):
    app, sf = test_app

    async def run():
        async with app.router.lifespan_context(app):
            async with await _client(app) as client:
                p = await client.post("/api/v1/projects",
                                      json={"name": "Frenvi"})
                assert p.status_code == 201
                pid = p.json()["id"]

                # create run
                r = await client.post(
                    f"/api/v1/projects/{pid}/intelligence",
                    json={"objective": "Grow weekly active users",
                          "autonomy_level": 1},
                )
                assert r.status_code == 201, r.text
                run = r.json()
                assert run["status"] == "queued"
                assert run["provider"] == "mock"
                assert run["job_id"]

                # list
                lst = await client.get(
                    f"/api/v1/projects/{pid}/intelligence")
                assert lst.status_code == 200
                assert lst.json()["total"] == 1

                # detail (queued — no steps yet)
                d = await client.get(
                    f"/api/v1/projects/{pid}/intelligence/{run['id']}")
                assert d.status_code == 200
                assert d.json()["run"]["id"] == run["id"]

                # cancel
                c = await client.post(
                    f"/api/v1/projects/{pid}/intelligence/{run['id']}/cancel")
                assert c.status_code == 200
                assert c.json()["status"] == "cancelled"

                # knowledge endpoint exists (empty)
                k = await client.get(
                    f"/api/v1/projects/{pid}/intelligence/knowledge")
                assert k.status_code == 200
                assert k.json()["items"] == []

                # invalid autonomy level rejected
                bad = await client.post(
                    f"/api/v1/projects/{pid}/intelligence",
                    json={"objective": "x" * 20, "autonomy_level": 9})
                assert bad.status_code == 422

    asyncio.run(run())


def test_intelligence_api_project_isolation(test_app):
    app, sf = test_app

    async def run():
        async with app.router.lifespan_context(app):
            async with await _client(app) as client:
                p1 = await client.post("/api/v1/projects", json={"name": "A"})
                p2 = await client.post("/api/v1/projects", json={"name": "B"})
                pid1, pid2 = p1.json()["id"], p2.json()["id"]
                r = await client.post(
                    f"/api/v1/projects/{pid1}/intelligence",
                    json={"objective": "Grow users", "autonomy_level": 0})
                rid = r.json()["id"]
                # project B cannot see project A's run
                d = await client.get(
                    f"/api/v1/projects/{pid2}/intelligence/{rid}")
                assert d.status_code == 404
                lst = await client.get(
                    f"/api/v1/projects/{pid2}/intelligence")
                assert lst.json()["total"] == 0

    asyncio.run(run())

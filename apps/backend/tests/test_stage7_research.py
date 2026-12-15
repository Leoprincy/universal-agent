"""Stage 7 tests: real research mission — search connectors, query
planning, evidence persistence, opportunity scoring/dedup, and the
orchestrator research pipeline. All external HTTP is mocked; nothing
here performs real network I/O.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.database.models import (
    Base,
    GrowthOpportunity,
    IntelligenceRun,
    KnowledgeItem,
    OpportunityResearchAssociation,
    Project,
    ResearchRecord,
)
from app.intelligence import connectors
from app.intelligence.connectors import (
    BraveSearchConnector,
    SourceResult,
)
from app.intelligence.orchestrator import run_intelligence
from app.intelligence.research import (
    build_search_queries,
    is_duplicate_title,
    score_opportunity,
    title_similarity,
)
from app.intelligence.service import IntelligenceService
from app.jobs.queue import UnavailableJobQueue
from app.main import create_app
from app.schemas.project import ProjectCreate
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


def _svc(session, settings=None):
    return IntelligenceService(
        session, queue=FakeQueue(), settings=settings or _settings()
    )


# ── Brave connector ──────────────────────────────────────────────────────


class _FakeResp:
    def __init__(self, status_code, payload=None, json_error=False):
        self.status_code = status_code
        self._payload = payload
        self._json_error = json_error

    def json(self):
        if self._json_error:
            raise ValueError("bad json")
        return self._payload


class _FakeAsyncClient:
    instances: list["_FakeAsyncClient"] = []

    def __init__(self, *a, responses=None, **kw):
        # Share the list across client instances so retries see the
        # remaining scripted responses.
        self._responses = responses if responses is not None else []
        self.requests: list[dict[str, Any]] = []
        _FakeAsyncClient.instances.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, url, headers=None):
        self.requests.append({"url": url, "headers": headers or {}})
        if not self._responses:
            raise AssertionError("unexpected extra request")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _brave_settings(key="test-key"):
    return _settings(
        research_search_provider="brave",
        brave_search_api_key=key,
    )


def _brave_payload(n=3):
    return {"web": {"results": [
        {"title": f"Result {i}", "url": f"https://example.com/r{i}",
         "description": f"Snippet {i}", "age": "2026-01-01"}
        for i in range(1, n + 1)
    ]}}


def _patch_httpx(monkeypatch, responses):
    _FakeAsyncClient.instances.clear()
    import httpx
    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda *a, **kw: _FakeAsyncClient(
                            responses=responses))


def test_brave_requires_api_key():
    conn = BraveSearchConnector(_settings(
        brave_search_api_key=None))
    results = asyncio.run(conn.search("test query"))
    assert results == []


def test_brave_parses_results(monkeypatch):
    _patch_httpx(monkeypatch, [_FakeResp(200, _brave_payload(3))])
    conn = BraveSearchConnector(_brave_settings())
    results = asyncio.run(conn.search("part-time jobs", max_results=3))
    assert len(results) == 3
    assert all(r.connector == "brave" and not r.simulated for r in results)
    assert results[0].url == "https://example.com/r1"
    assert results[0].metadata["rank"] == 1
    req = _FakeAsyncClient.instances[0].requests[0]
    assert "q=part-time+jobs" in req["url"] or "q=part-time" in req["url"]
    assert req["headers"]["X-Subscription-Token"] == "test-key"


def test_brave_http_error_fails_closed(monkeypatch):
    _patch_httpx(monkeypatch, [_FakeResp(403, {})])
    conn = BraveSearchConnector(_brave_settings())
    assert asyncio.run(conn.search("q")) == []


def test_brave_retries_on_429(monkeypatch):
    _patch_httpx(monkeypatch, [
        _FakeResp(429, {}), _FakeResp(200, _brave_payload(1)),
    ])
    conn = BraveSearchConnector(_brave_settings())
    results = asyncio.run(conn.search("q", max_results=1))
    assert len(results) == 1
    total_reqs = sum(len(c.requests) for c in _FakeAsyncClient.instances)
    assert total_reqs == 2


def test_brave_network_error_fails_closed(monkeypatch):
    import httpx
    _patch_httpx(monkeypatch, [httpx.ConnectError("no route")])
    conn = BraveSearchConnector(_brave_settings())
    assert asyncio.run(conn.search("q")) == []


def test_brave_non_json_fails_closed(monkeypatch):
    _patch_httpx(monkeypatch, [_FakeResp(200, json_error=True)])
    conn = BraveSearchConnector(_brave_settings())
    assert asyncio.run(conn.search("q")) == []


def test_brave_key_never_in_url(monkeypatch):
    _patch_httpx(monkeypatch, [_FakeResp(200, _brave_payload(1))])
    conn = BraveSearchConnector(_brave_settings(key="super-secret"))
    asyncio.run(conn.search("q"))
    url = _FakeAsyncClient.instances[0].requests[0]["url"]
    assert "super-secret" not in url


# ── query planning / dedup / scoring (pure) ──────────────────────────────


def test_build_queries_uses_context():
    qs = build_search_queries(
        "Find employers who need part-time staff",
        project_name="Frenvi", category="jobs",
        target_audience="small businesses",
        parameters={"geography": "US", "competitors": ["Indeed", "Snagajob"]},
        cap=6,
    )
    assert qs[0].startswith("Find employers")
    assert any("US" in q for q in qs)
    assert any("Indeed" in q for q in qs)
    assert len(qs) == len(set(q.lower() for q in qs))  # all distinct
    assert len(qs) <= 6


def test_build_queries_minimal_objective_only():
    qs = build_search_queries("Grow signups", cap=4)
    assert qs and all("Grow signups" in q for q in qs)


def test_build_queries_empty_objective():
    assert build_search_queries("   ") == []


def test_duplicate_title_detection():
    existing = ["Same-day shift alerts for urgent hourly roles"]
    assert is_duplicate_title(
        "Same-day shift alerts for urgent hourly roles!", existing)
    assert is_duplicate_title(
        "Urgent hourly roles same day shift alerts", existing)
    assert not is_duplicate_title(
        "Employer self-serve shift posting wizard", existing)


def test_title_similarity_bounds():
    assert title_similarity("a b c", "a b c") == 1.0
    assert title_similarity("a b", "x y") == 0.0


def test_score_opportunity_bounds_and_breakdown():
    s = score_opportunity(
        estimated_impact="high", estimated_effort="low",
        estimated_cost="low", time_to_validate="weeks",
        risks=[], unsupported_assumptions=[],
        evidence_resolved=3, evidence_refs_total=3,
    )
    assert 0 <= s["score"] <= 100
    assert s["computed_by"] == "deterministic"
    assert s["score_version"] == "uga-score-v1"
    assert set(s["breakdown"]) == {
        "potential_impact", "evidence_strength", "feasibility",
        "cost_effort", "time_to_validate", "risk",
    }
    # weights sum to 1
    assert sum(f["weight"] for f in s["breakdown"].values()
               if isinstance(f, dict) and "weight" in f) == pytest.approx(1.0)


def test_score_penalizes_weak_evidence_and_risk():
    strong = score_opportunity(
        estimated_impact="high", estimated_effort="low",
        evidence_resolved=3, evidence_refs_total=3, risks=[])
    weak = score_opportunity(
        estimated_impact="high", estimated_effort="low",
        evidence_resolved=0, evidence_refs_total=3,
        risks=["r1", "r2", "r3"], unsupported_assumptions=["a1"])
    assert weak["score"] < strong["score"]
    assert weak["breakdown"]["evidence_strength"]["subscore"] == 0.0


# ── orchestrator research pipeline (stub connector + fetcher) ────────────


class _StubConnector:
    name = "stub_search"
    simulated = False

    def __init__(self, results):
        self._results = results
        self.queries: list[str] = []

    async def search(self, query, *, max_results=5, timeout=None):
        self.queries.append(query)
        return self._results[:max_results]


def _src(url, title, content="snippet text"):
    return SourceResult(
        type="search_result", ref=url, title=title, url=url,
        content=content, connector="stub_search", simulated=False,
        metadata={"rank": 1},
    )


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
        name="Frenvi", description="Part-time jobs platform",
        category="mobile_app", target_audience="employers",
    ))
    s.close()
    yield factory, project.id
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys = OFF;")
        Base.metadata.drop_all(bind=conn)


def _mk_run(sf, pid, level=1, **kw):
    s = sf()
    try:
        params = kw.pop("parameters", None)
        return asyncio.run(_svc(s).create_run(
            pid, objective=kw.pop("objective", "Find growth opportunities"),
            autonomy_level=level, actor="tester",
            parameters=params, **kw,
        ))
    finally:
        s.close()


def _patch_pipeline(monkeypatch, connector, page_text="Real page content about hiring."):
    import app.intelligence.connectors as conn_mod
    import app.intelligence.fetcher as fetch_mod
    monkeypatch.setattr(conn_mod, "configured_connector",
                        lambda settings: connector)

    async def fake_fetch(url, include_raw=False, timeout=None):
        return {"url": url, "status": 200, "text": page_text}

    monkeypatch.setattr(fetch_mod, "fetch_public_url", fake_fetch)


def test_research_mission_creates_evidence_and_scored_opportunities(
        sf, monkeypatch):
    factory, pid = sf
    conn = _StubConnector([
        _src("https://a.example.com/employers", "Employer hiring guide"),
        _src("https://b.example.com/market", "Part-time market report"),
    ])
    _patch_pipeline(monkeypatch, conn)
    run = _mk_run(
        factory, pid, level=1,
        objective="Find growth opportunities for part-time hiring",
        parameters={"geography": "US", "market_category": "staffing"},
    )
    result = asyncio.run(run_intelligence(factory, _settings(), run.id))
    assert result["research"]["queries"] >= 2
    assert result["research"]["results"] >= 2
    assert result["research"]["evidence_records"] >= 2
    assert result["opportunities"]["created"] >= 1

    s = factory()
    try:
        r = s.get(IntelligenceRun, run.id)
        assert r.status == "succeeded"
        assert r.parameters_json["geography"] == "US"
        records = s.scalars(select(ResearchRecord).where(
            ResearchRecord.project_id == pid)).all()
        assert len(records) >= 2
        assert all((x.metadata_json or {}).get("intelligence_sourced")
                   for x in records)
        opps = s.scalars(select(GrowthOpportunity).where(
            GrowthOpportunity.project_id == pid)).all()
        assert opps
        for opp in opps:
            ranking = (opp.metadata_json or {}).get("ranking") or {}
            assert "score" in ranking and "breakdown" in ranking
            assert ranking["computed_by"] == "deterministic"
        # mock-provider evidence_refs cite no real URL — correctly
        # unresolved, so no associations are expected in this test
        # (association coverage lives in the dedicated test below).
    finally:
        s.close()


class _CitingProvider:
    """Returns schema-valid drafts whose evidence_refs cite real URLs."""

    name = "citing"

    async def complete(self, *, task, system, user, max_tokens=2048,
                       timeout=None):
        if task == "research_synthesis":
            payload = {"findings": [{
                "kind": "market", "title": "Employer demand exists",
                "content": "Employers struggle to find part-time staff.",
                "confidence": 0.7,
                "source_ref": "https://a.example.com/employers",
            }]}
        elif task == "opportunity_generation":
            payload = {"opportunities": [{
                "title": "Niche part-time staffing marketplace",
                "problem_statement": "Small employers cannot find "
                                     "reliable part-time workers.",
                "hypothesis": "A focused marketplace will convert better "
                              "than general job boards.",
                "proposed_mechanism": "Employer dashboard + vetted pool.",
                "target_audience": "Independent retailers",
                "category": "acquisition",
                "estimated_impact": "high",
                "estimated_effort": "medium",
                "estimated_cost": "medium",
                "time_to_validate": "weeks",
                "confidence_score": 0.6,
                "validation_method": "Landing page smoke test",
                "evidence_refs": ["https://a.example.com/employers",
                                  "https://b.example.com/market"],
                "dependencies": [], "risks": ["cold start"],
                "suggested_next_action": "Interview 5 employers",
                "unsupported_assumptions": ["willingness to pay"],
            }]}
        else:
            payload = {"name": "Plan", "strategic_vision": "x" * 20,
                       "target_audience": "employers",
                       "time_horizon": "90d"}
        return type("R", (), {
            "text": json.dumps(payload), "provider": "citing",
            "model": "citing-1", "simulated": False,
            "prompt_tokens": 1, "completion_tokens": 1,
        })()


def test_research_mission_evidence_association(sf, monkeypatch):
    factory, pid = sf
    conn = _StubConnector([
        _src("https://a.example.com/employers", "Employer hiring guide"),
        _src("https://b.example.com/market", "Part-time market report"),
    ])
    _patch_pipeline(monkeypatch, conn)
    import app.intelligence.orchestrator as orch
    monkeypatch.setattr(orch, "get_provider",
                        lambda settings: _CitingProvider())
    run = _mk_run(factory, pid, level=1,
                  objective="Find growth opportunities for hiring")
    result = asyncio.run(run_intelligence(factory, _settings(), run.id))
    assert result["opportunities"]["created"] == 1

    s = factory()
    try:
        opp = s.scalar(select(GrowthOpportunity).where(
            GrowthOpportunity.project_id == pid))
        ranking = (opp.metadata_json or {}).get("ranking") or {}
        # both refs resolved to real persisted records
        assert ranking["breakdown"]["evidence_strength"]["subscore"] > 0
        assocs = s.scalars(select(OpportunityResearchAssociation).where(
            OpportunityResearchAssociation.opportunity_id == opp.id)
        ).all()
        assert len(assocs) == 2
        rec_ids = {a.research_id for a in assocs}
        records = s.scalars(select(ResearchRecord).where(
            ResearchRecord.id.in_(rec_ids))).all()
        assert {r.source_url for r in records} == {
            "https://a.example.com/employers",
            "https://b.example.com/market",
        }
    finally:
        s.close()


def test_research_mission_dedupes_repeat_runs(sf, monkeypatch):
    factory, pid = sf
    conn = _StubConnector([_src("https://a.example.com/x", "Same source")])
    _patch_pipeline(monkeypatch, conn)
    settings = _settings()
    for i in range(2):
        run = _mk_run(factory, pid, level=1,
                      objective=f"Find opportunities run {i}")
        asyncio.run(run_intelligence(factory, settings, run.id))
    s = factory()
    try:
        opps = s.scalars(select(GrowthOpportunity).where(
            GrowthOpportunity.project_id == pid)).all()
        # mock provider emits the same 2 opportunity titles each run —
        # the second run must suppress them as duplicates.
        titles = [o.title for o in opps]
        assert len(titles) == len(set(titles))
        records = s.scalars(select(ResearchRecord).where(
            ResearchRecord.project_id == pid)).all()
        # evidence dedupe: same URL -> single research record
        urls = [x.source_url for x in records if x.source_url]
        assert len(urls) == len(set(urls))
    finally:
        s.close()


def test_research_mission_no_connector_still_runs(sf):
    factory, pid = sf
    run = _mk_run(factory, pid, level=0)
    result = asyncio.run(run_intelligence(factory, _settings(), run.id))
    assert result["findings"] >= 1
    s = factory()
    try:
        assert s.get(IntelligenceRun, run.id).status == "succeeded"
    finally:
        s.close()


# ── API: parameters, capabilities, isolation ─────────────────────────────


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


def test_api_run_with_parameters_and_capabilities(test_app):
    app, sf = test_app

    async def run():
        async with app.router.lifespan_context(app):
            async with await _client(app) as client:
                p = await client.post("/api/v1/projects",
                                      json={"name": "Frenvi"})
                pid = p.json()["id"]
                caps = await client.get(
                    f"/api/v1/projects/{pid}/intelligence/capabilities")
                assert caps.status_code == 200
                body = caps.json()
                assert body["search_provider"] == "none"
                assert body["search_configured"] is False
                assert body["model_provider"] == "mock"
                assert body["model_simulated"] is True

                r = await client.post(
                    f"/api/v1/projects/{pid}/intelligence",
                    json={
                        "objective": "Find part-time hiring growth opportunities",
                        "autonomy_level": 1,
                        "parameters": {
                            "target_audience": "small businesses",
                            "geography": "US",
                            "market_category": "part-time staffing",
                            "competitors": ["Indeed", "Snagajob"],
                            "constraints": "bootstrapped",
                        },
                    },
                )
                assert r.status_code == 201, r.text
                run = r.json()
                assert run["parameters_json"]["geography"] == "US"
                assert run["parameters_json"]["competitors"] == [
                    "Indeed", "Snagajob"]

                # invalid parameter types rejected
                bad = await client.post(
                    f"/api/v1/projects/{pid}/intelligence",
                    json={
                        "objective": "x" * 20,
                        "parameters": {"geography": "x" * 500},
                    },
                )
                assert bad.status_code == 422

    asyncio.run(run())


def test_api_parameters_project_isolation(test_app):
    app, sf = test_app

    async def run():
        async with app.router.lifespan_context(app):
            async with await _client(app) as client:
                p1 = await client.post("/api/v1/projects", json={"name": "A"})
                p2 = await client.post("/api/v1/projects", json={"name": "B"})
                pid1, pid2 = p1.json()["id"], p2.json()["id"]
                r = await client.post(
                    f"/api/v1/projects/{pid1}/intelligence",
                    json={"objective": "Grow users", "autonomy_level": 0,
                          "parameters": {"geography": "US"}})
                rid = r.json()["id"]
                d = await client.get(
                    f"/api/v1/projects/{pid2}/intelligence/{rid}")
                assert d.status_code == 404
                caps = await client.get(
                    f"/api/v1/projects/{pid2}/intelligence/capabilities")
                assert caps.status_code == 200
                assert caps.json()["project_id"] == pid2

    asyncio.run(run())


def test_repair_payload_coerces_small_model_output():
    """Local models emit '85%', '40%', string evidence_refs — repair must
    coerce them so schema validation succeeds without weakening contracts."""
    from app.intelligence.contracts import OpportunitiesBatch
    from app.intelligence.orchestrator import _repair_payload

    bad = {"opportunities": [{
        "title": "Employer outreach pilot",
        "problem_statement": "Employers struggle to find reliable part-time staff quickly.",
        "hypothesis": "Direct outreach converts to postings.",
        "proposed_mechanism": "Concierge onboarding for first 50 employers.",
        "target_audience": "Independent retailers",
        "category": "acquisition",
        "estimated_impact": "40%",
        "estimated_effort": "3",
        "confidence_score": "75%",
        "evidence_refs": "source A - employers cite slow hiring",
        "risks": "Low adoption",
    }]}
    repaired = _repair_payload(OpportunitiesBatch, bad)
    batch = OpportunitiesBatch.model_validate(repaired)
    opp = batch.opportunities[0]
    assert opp.estimated_impact in ("low", "medium", "high", "critical")
    assert opp.confidence_score == 0.75
    assert isinstance(opp.evidence_refs, list) and opp.evidence_refs


def test_repair_payload_leaves_valid_data_untouched():
    from app.intelligence.contracts import FindingsBatch
    from app.intelligence.orchestrator import _repair_payload

    good = {"findings": [{
        "kind": "market", "title": "Part-time demand is recurring",
        "content": "Multiple sources indicate recurring hourly hiring.",
        "confidence": 0.7, "source_ref": "https://example.com",
    }]}
    repaired = _repair_payload(FindingsBatch, good)
    batch = FindingsBatch.model_validate(repaired)
    assert batch.findings[0].confidence == 0.7

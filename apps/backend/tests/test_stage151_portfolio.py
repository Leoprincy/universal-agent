"""Stage 15.1 — cross-product intelligence foundation tests.

Covers portfolio overview, capability profiles, business-model
identification, missing-information honesty, capability discovery,
project isolation and compatibility with existing project APIs.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="no test db")

from app.database.models import (
    GrowthLoop,
    GrowthStrategy,
    IntegrationProvider,
    Project,
    StrategyGoal,
    TargetProfile,
)
from app.services.portfolio import PortfolioService


@pytest.fixture
def session():
    eng = create_engine(TEST_DB)
    S = sessionmaker(bind=eng)
    s = S()
    yield s
    s.close()
    eng.dispose()


def _project(session, **kw) -> Project:
    defaults = dict(
        name="p151-" + uuid.uuid4().hex[:8],
        slug="p151-" + uuid.uuid4().hex[:8],
        category="other",
        status="active",
        owner="default",
    )
    defaults.update(kw)
    p = Project(**defaults)
    session.add(p)
    session.commit()
    return p


def _goal(session, project_id, **kw) -> StrategyGoal:
    strategy = GrowthStrategy(
        id=str(uuid.uuid4()),
        project_id=project_id,
        name="strat",
        slug="strat-" + uuid.uuid4().hex[:6],
        strategic_vision="v",
        target_audience="t",
        time_horizon="90d",
        status="active",
    )
    session.add(strategy)
    session.flush()
    g = StrategyGoal(
        project_id=project_id,
        strategy_id=strategy.id,
        name=kw.pop("name", "goal"),
        metric_name=kw.pop("metric_name", "signups"),
        metric_unit=kw.pop("metric_unit", "count"),
        baseline_value=kw.pop("baseline_value", 0),
        current_value=kw.pop("current_value", 5),
        target_value=kw.pop("target_value", 100),
        status=kw.pop("status", "on_track"),
        deadline=kw.pop("deadline", None),
    )
    session.add(g)
    session.commit()
    return g


def test_multiple_projects_different_business_models(session):
    p1 = _project(
        session,
        name="SaaS Co",
        slug="saas-co-" + uuid.uuid4().hex[:6],
        category="saas",
        description="B2B bookkeeping SaaS for accounting firms",
    )
    p2 = _project(
        session,
        name="Decl Model",
        slug="decl-" + uuid.uuid4().hex[:6],
        metadata_json={"business_model": "marketplace_take_rate"},
    )
    p3 = _project(
        session,
        name="Unknown Co",
        slug="unk-" + uuid.uuid4().hex[:6],
        category="other",
        description=None,
    )
    svc = PortfolioService(session)
    profs = {p.slug: svc.project_profile(p) for p in (p1, p2, p3)}
    # p1: category saas -> inferred b2b_saas (low confidence)
    assert profs[p1.slug]["business_model"]["value"] == "b2b_saas"
    assert profs[p1.slug]["business_model"]["source"] == "inferred"
    assert profs[p1.slug]["business_model"]["confidence"] == "low"
    # p2: explicit metadata wins over inference
    assert profs[p2.slug]["business_model"]["value"] == "marketplace_take_rate"
    assert profs[p2.slug]["business_model"]["source"] == "metadata"
    assert profs[p2.slug]["business_model"]["confidence"] == "declared"
    # p3: nothing known -> honest unknown
    assert profs[p3.slug]["business_model"]["value"] is None
    assert profs[p3.slug]["business_model"]["source"] == "unknown"
    assert "business_model" in profs[p3.slug]["missing_information"]


def test_missing_and_incomplete_information_is_honest(session):
    p = _project(session, name="bare", slug="bare-" + uuid.uuid4().hex[:6])
    prof = PortfolioService(session).project_profile(p)
    assert prof["target_audience"]["value"] is None
    assert prof["growth_objectives"] == []
    assert prof["integrations"] == []
    assert prof["autonomous_capabilities"]["loops"] == []
    missing = set(prof["missing_information"])
    assert {"business_model", "target_audience", "growth_objectives",
            "integrations", "autonomous_loops"} <= missing


def test_capability_discovery(session):
    p = _project(
        session,
        name="full",
        slug="full-" + uuid.uuid4().hex[:6],
        target_audience="University students",
        category="mobile_app",
    )
    session.add(
        IntegrationProvider(
            project_id=p.id, name="github", adapter_type="git",
            enabled=True, sandbox_only=False,
            rate_limit_per_minute=30,
        )
    )
    session.add(
        IntegrationProvider(
            project_id=p.id, name="sandbox-api", adapter_type="http",
            enabled=True, sandbox_only=True, rate_limit_per_minute=10,
        )
    )
    session.add(
        GrowthLoop(
            id=str(uuid.uuid4()), project_id=p.id, name="loop1",
            objective="grow", mode="observe_only", status="active",
            cycle_interval_hours=12, cycles_run=3,
        )
    )
    _goal(session, p.id, name="signups", target_value=500)
    session.add(
        TargetProfile(
            id=str(uuid.uuid4()), project_id=p.id, name="tp",
            target_type="customer",
        )
    )
    session.commit()

    prof = PortfolioService(session).project_profile(p)
    assert prof["target_audience"]["value"] == "University students"
    assert prof["target_audience"]["source"] == "project.target_audience"
    assert len(prof["integrations"]) == 2
    sandboxed = {
        i["name"] for i in prof["integrations"] if i["sandbox_only"]
    }
    assert sandboxed == {"sandbox-api"}
    assert prof["operational_constraints"]["min_integration_rate_limit_per_minute"] == 10
    assert prof["operational_constraints"]["sandbox_only_integrations"] == ["sandbox-api"]
    assert prof["operational_constraints"]["growth_loop_cycle_hours"] == [12]
    assert prof["autonomous_capabilities"]["loops"][0]["mode"] == "observe_only"
    assert prof["autonomous_capabilities"]["loops"][0]["cycles_run"] == 3
    assert prof["growth_objectives"][0]["target_value"] == 500.0
    assert prof["growth_objectives"][0]["metric_name"] == "signups"
    # completeness now only misses business_model/audience-fallback is set
    assert "integrations" not in prof["missing_information"]
    assert "autonomous_loops" not in prof["missing_information"]


def test_target_audience_falls_back_to_target_profile(session):
    p = _project(session, name="tp", slug="tp-" + uuid.uuid4().hex[:6])
    session.add(
        TargetProfile(
            id=str(uuid.uuid4()), project_id=p.id, name="tp1",
            target_type="customer", target_audience="SMB founders",
        )
    )
    session.commit()
    prof = PortfolioService(session).project_profile(p)
    assert prof["target_audience"]["value"] == "SMB founders"
    assert prof["target_audience"]["source"] == "target_profile"


def test_abandoned_goals_excluded(session):
    p = _project(session, name="g", slug="g-" + uuid.uuid4().hex[:6])
    _goal(session, p.id, name="live", status="on_track")
    _goal(session, p.id, name="dead", status="abandoned")
    prof = PortfolioService(session).project_profile(p)
    names = {g["name"] for g in prof["growth_objectives"]}
    assert names == {"live"}


def test_overview_lists_projects_with_summaries(session):
    p1 = _project(
        session, name="ov1", slug="ov1-" + uuid.uuid4().hex[:6],
        category="saas",
    )
    p2 = _project(
        session, name="ov2", slug="ov2-" + uuid.uuid4().hex[:6],
        owner="other-owner",
    )
    svc = PortfolioService(session)
    overview = svc.overview(owner="default")
    slugs = {i["slug"] for i in overview["projects"]}
    assert p1.slug in slugs
    assert p2.slug not in slugs  # isolation: other owner excluded
    item = next(i for i in overview["projects"] if i["slug"] == p1.slug)
    assert item["business_model"] == "b2b_saas"
    assert item["business_model_source"] == "inferred"
    assert item["product_category"] == "saas"
    assert "goal_count" in item and "missing_information" in item
    # unfiltered overview includes both
    allov = svc.overview()
    assert p2.slug in {i["slug"] for i in allov["projects"]}


def test_metadata_flags_surface_in_profile(session):
    p = _project(
        session,
        name="flags",
        slug="flags-" + uuid.uuid4().hex[:6],
        metadata_json={
            "autonomy_level": "assisted",
            "execution_disabled": True,
            "growth_loop_disabled": True,
            "budget": {"daily_limit": 5, "currency": "USD"},
        },
    )
    prof = PortfolioService(session).project_profile(p)
    caps = prof["autonomous_capabilities"]
    assert caps["autonomy_level"] == "assisted"
    assert caps["execution_disabled"] is True
    assert caps["growth_loop_disabled"] is True
    constraints = prof["operational_constraints"]
    assert constraints["execution_disabled"] is True
    assert constraints["budget"]["daily_limit"] == 5


def test_existing_project_api_compatibility(session):
    """Portfolio layer must not disturb the existing project API."""
    from app.services.project import ProjectService

    p = _project(session, name="compat", slug="compat-" + uuid.uuid4().hex[:6])
    svc = ProjectService(session)
    fetched = svc.get_project(p.slug, owner="default")
    assert fetched is not None and fetched.id == p.id
    items, total = svc.list_projects(owner="default")
    assert any(i.id == p.id for i in items)

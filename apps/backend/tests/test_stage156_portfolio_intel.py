"""Stage 15.6 — portfolio intelligence & resource optimization tests."""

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
    BudgetReservation,
    Campaign,
    CampaignApproval,
    CampaignRecipient,
    Experiment,
    GrowthStrategy,
    Project,
)
from app.services.portfolio_intel import PortfolioIntelService


@pytest.fixture
def session():
    eng = create_engine(TEST_DB)
    S = sessionmaker(bind=eng)
    s = S()
    yield s
    s.close()
    eng.dispose()


def _project(session, owner="default", **kw) -> Project:
    defaults = dict(
        name="i156-" + uuid.uuid4().hex[:8],
        slug="i156-" + uuid.uuid4().hex[:8],
        category="saas",
        status="active",
        owner=owner,
        target_audience="SMB",
        metadata_json={},
    )
    defaults.update(kw)
    p = Project(**defaults)
    session.add(p)
    session.commit()
    return p


def _strategy(session, project):
    s = GrowthStrategy(
        project_id=project.id, name="strat",
        slug="strat-" + uuid.uuid4().hex[:6],
        strategic_vision="v", target_audience="t",
        time_horizon="30d", status="active",
    )
    session.add(s)
    session.commit()
    return s


def test_assessment_multiple_projects(session):
    p1 = _project(session, name="healthy")
    p2 = _project(session, name="struggling", status="paused")
    _strategy(session, p1)
    _strategy(session, p2)
    out = PortfolioIntelService(session).assess(owner="default")
    assert out["portfolio"]["total_projects"] >= 2
    slugs = {r["slug"] for r in out["projects"]}
    assert {p1.slug, p2.slug} <= slugs
    # paused project flagged
    paused = next(r for r in out["projects"] if r["slug"] == p2.slug)
    assert any(f["flag"] == "project_inactive" for f in paused["attention_flags"])
    # sorted by attention score desc
    scores = [r["attention_score"] for r in out["projects"]]
    assert scores == sorted(scores, reverse=True)


def test_pending_approvals_flagged(session):
    p = _project(session)
    strat = _strategy(session, p)
    camp = Campaign(
        project_id=p.id, name="c", channel="email", status="review",
    )
    session.add(camp)
    session.flush()
    session.add(CampaignApproval(
        project_id=p.id, campaign_id=camp.id, action="send",
        channel="email", max_recipients=10, max_per_day=5,
    ))
    session.commit()
    out = PortfolioIntelService(session).assess(owner="default")
    row = next(r for r in out["projects"] if r["slug"] == p.slug)
    assert row["operations"]["pending_approvals"] == 1
    assert any(f["flag"] == "pending_approvals" for f in row["attention_flags"])


def test_budget_pressure_and_conflict(session):
    p1 = _project(session, metadata_json={"daily_budget_usd": 100})
    p2 = _project(session, metadata_json={"daily_budget_usd": 100})
    for p, amt in ((p1, 90), (p2, 85)):
        session.add(BudgetReservation(
            id=str(uuid.uuid4()),
            project_id=p.id, amount=amt, status="committed",
            idempotency_key="k-" + uuid.uuid4().hex[:8],
        ))
    session.commit()
    recs = PortfolioIntelService(session).recommend(owner="default")
    conflicts = [r for r in recs["recommendations"]
                 if r["kind"] == "resource_conflict"]
    assert conflicts, "expected a budget-contention recommendation"
    assert "does NOT move budgets" in conflicts[0]["trade_offs"][0]


def test_missing_financial_data_honest(session):
    p = _project(session, metadata_json={})
    out = PortfolioIntelService(session).assess(owner="default")
    row = next(r for r in out["projects"] if r["slug"] == p.slug)
    assert row["operations"]["daily_budget"] is None
    assert row["operations"]["budget_utilization"] is None


def test_campaign_failure_rate_flag(session):
    p = _project(session)
    camp = Campaign(
        project_id=p.id, name="c", channel="email", status="completed",
    )
    session.add(camp)
    session.flush()
    for state in ("delivered", "bounced", "bounced", "failed"):
        session.add(CampaignRecipient(
            project_id=p.id, campaign_id=camp.id, state=state,
            idempotency_key="k-" + uuid.uuid4().hex[:10],
        ))
    session.commit()
    out = PortfolioIntelService(session).assess(owner="default")
    row = next(r for r in out["projects"] if r["slug"] == p.slug)
    assert row["campaigns"]["failure_rate"] == pytest.approx(0.75)
    assert any(f["flag"] == "deliverability" for f in row["attention_flags"])


def test_insufficient_evidence_recommendation(session):
    p = _project(session)
    _strategy(session, p)  # strategy but zero experiments
    recs = PortfolioIntelService(session).recommend(owner="default")
    insuff = [r for r in recs["recommendations"]
              if r["kind"] == "insufficient_evidence"]
    assert insuff
    assert p.slug in insuff[0]["action"]


def test_recommendations_have_alternatives_and_tradeoffs(session):
    p = _project(session, status="paused")
    _strategy(session, p)
    recs = PortfolioIntelService(session).recommend(owner="default")
    assert recs["total"] >= 1
    for r in recs["recommendations"]:
        assert r["alternatives"], "every recommendation needs alternatives"
        assert r["trade_offs"], "every recommendation needs trade-offs"
        assert "confidence" in r


def test_project_isolation(session):
    pa = _project(session, owner="owner-a")
    pb = _project(session, owner="owner-b")
    out_a = PortfolioIntelService(session).assess(owner="owner-a")
    out_b = PortfolioIntelService(session).assess(owner="owner-b")
    assert {r["project_id"] for r in out_a["projects"]} == {pa.id} or \
        pb.id not in {r["project_id"] for r in out_a["projects"]}
    assert pb.id not in {r["project_id"] for r in out_a["projects"]}
    assert pa.id not in {r["project_id"] for r in out_b["projects"]}

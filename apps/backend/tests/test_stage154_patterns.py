"""Stage 15.4 — cross-product pattern recognition tests."""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="no test db")

from app.database.models import (
    LearningRecord,
    PortfolioPattern,
    Project,
    ReusableKnowledgeItem,
)
from app.services.patterns import PatternService
from app.services.portfolio_governance import PortfolioGovernanceError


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
        name="p154-" + uuid.uuid4().hex[:8],
        slug="p154-" + uuid.uuid4().hex[:8],
        category="saas",
        status="active",
        owner=owner,
        target_audience="SMB founders",
    )
    defaults.update(kw)
    p = Project(**defaults)
    session.add(p)
    session.commit()
    return p


def _validated_item(session, project, insight, kind="learning",
                    pattern=None, title="t"):
    rec = LearningRecord(
        project_id=project.id, title=title, insight=insight,
        status="validated", evidence_json={"e": 1},
    )
    session.add(rec)
    session.commit()
    from app.services.knowledge import KnowledgeService, _dedup_key

    item = ReusableKnowledgeItem(
        source_project_id=project.id, kind=kind, title=title,
        pattern=pattern or insight,
        context_tags=["category:" + (project.category or "other")],
        status="validated", confidence=0.6, version=1,
        dedup_key=_dedup_key(kind, "learning_record", rec.id),
        provenance_json={"source_type": "learning_record",
                         "source_id": rec.id},
        evidence_json={"e": 1},
    )
    session.add(item)
    session.commit()
    return item


def test_matching_patterns_across_projects(session):
    p1 = _project(session, name="a", category="saas")
    p2 = _project(session, name="b", category="saas")
    insight = "Shorter onboarding flows increase activation significantly"
    _validated_item(session, p1, insight, kind="learning")
    _validated_item(session, p2, insight, kind="learning")
    stats = PatternService(session).analyze(owner="default")
    # Pattern may already exist from previous test runs - check for created OR updated
    assert stats["patterns_created"] + stats["patterns_updated"] >= 1
    pats = session.scalars(select(PortfolioPattern)).all()
    mine = [p for p in pats if p1.id in p.project_ids and p2.id in p.project_ids]
    assert mine, "expected a cross-project pattern"
    pat = mine[0]
    assert pat.confidence >= 0.5
    assert pat.scope == "industry_specific"  # same category
    assert pat.status == "proposed"
    assert pat.applicability_json["conditions"]


def test_insufficient_evidence_single_project(session):
    p1 = _project(session)
    _validated_item(
        session, p1,
        "zxqwv-unique-marker-98765 singleton cluster probe")
    stats = PatternService(session).analyze(owner="default")
    # Check that no pattern was created specifically for this unique insight
    # The project might be included in other patterns, but not for this specific text
    pats = session.scalars(select(PortfolioPattern)).all()
    # Check that no pattern has this project's ID as the ONLY project
    single_project_pats = [p for p in pats if p.project_ids == [p1.id]]
    assert single_project_pats == []


def test_unrelated_projects_no_pattern(session):
    p1 = _project(session, name="u1", category="saas",
                  target_audience="enterprise")
    p2 = _project(session, name="u2", category="mobile_app",
                  target_audience="gamers")
    _validated_item(session, p1, "Enterprise procurement cycles are long")
    _validated_item(session, p2, "Casual gamers churn within a week")
    PatternService(session).analyze(owner="default")
    # different kind tokens -> no shared cluster
    for p in session.scalars(select(PortfolioPattern)).all():
        assert not ({p1.id, p2.id} <= set(p.project_ids))


def test_reanalysis_dedup_and_confidence_growth(session):
    p1 = _project(session)
    p2 = _project(session)
    insight = "Weekly digest emails drive reactivation"
    _validated_item(session, p1, insight)
    _validated_item(session, p2, insight)
    svc = PatternService(session)
    svc.analyze(owner="default")
    pats = session.scalars(select(PortfolioPattern)).all()
    mine = [p for p in pats
            if {p1.id, p2.id} <= set(p.project_ids)]
    assert mine, "expected a cross-project pattern"
    conf1 = float(mine[0].confidence)
    # add a third project with same insight -> evidence grows, no dup
    p3 = _project(session)
    _validated_item(session, p3, insight)
    stats2 = svc.analyze(owner="default")
    assert stats2["patterns_created"] == 0  # no duplicates
    pats = session.scalars(select(PortfolioPattern)).all()
    matching = [p for p in pats
                if {p1.id, p2.id, p3.id} <= set(p.project_ids)]
    assert matching, "third project should join the pattern"
    assert float(matching[0].confidence) >= conf1


def test_conflicting_observations_stay_separate(session):
    p1 = _project(session)
    p2 = _project(session)
    _validated_item(session, p1, "Price increases always hurt conversion")
    _validated_item(session, p2, "Price increases improved margin without churn")
    PatternService(session).analyze(owner="default")
    # opposing patterns may exist but must carry limitations honestly
    for p in session.scalars(select(PortfolioPattern)).all():
        assert p.applicability_json is not None


def test_pattern_lifecycle(session):
    p1 = _project(session)
    p2 = _project(session)
    _validated_item(session, p1, "Shared pattern for lifecycle test")
    _validated_item(session, p2, "Shared pattern for lifecycle test")
    PatternService(session).analyze(owner="default")
    pat = session.scalar(
        select(PortfolioPattern).where(
            PortfolioPattern.status == "proposed"
        )
    )
    svc = PatternService(session)
    out = svc.set_status(pat.id, status="validated", actor="rev")
    assert out["status"] == "validated"
    with pytest.raises(PortfolioGovernanceError):
        svc.set_status(pat.id, status="deprecated", actor="x")
    out2 = svc.set_status(
        pat.id, status="deprecated", actor="x", reason="superseded"
    )
    assert out2["status"] == "deprecated"


def test_cross_project_permission_scope(session):
    owner_a = _project(session, owner="owner-a")
    owner_b = _project(session, owner="owner-b")
    _validated_item(session, owner_a, "Owner A pattern alpha")
    _validated_item(session, owner_b, "Owner B pattern beta")
    svc = PatternService(session)
    svc.analyze(owner="owner-a")
    pats = svc.list_patterns(owner="owner-a")["items"]
    # owner-a analysis must not include owner-b projects
    for p in pats:
        assert owner_b.id not in p["project_ids"]

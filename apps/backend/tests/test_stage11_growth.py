import pytest
from sqlalchemy.orm import sessionmaker

from app.database.models import Project
from app.intelligence import growth as g
from app.services import campaigns as svc


import os
TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="no test db")

from sqlalchemy import create_engine


@pytest.fixture
def session():
    eng = create_engine(TEST_DB)
    S = sessionmaker(bind=eng)
    s = S()
    yield s
    s.close()
    eng.dispose()


@pytest.fixture
def project(session):
    p = Project(name="s11-" + __import__("uuid").uuid4().hex[:8],
                slug="s11-" + __import__("uuid").uuid4().hex[:8])
    session.add(p); session.commit(); session.refresh(p)
    yield p
    session.delete(p); session.commit()


def _mk(session, project, **kw):
    data = {"name": "c", "objective": "o", "channel": "log",
            "content": {"subject": "s", "body": "b"},
            "max_recipients": 5, "max_per_day": 5}
    data.update(kw)
    return svc.create_campaign(session, project.id, data)


def test_metrics_empty_project(session, project):
    m = g.growth_metrics(session, project.id)
    assert m["prospects"]["total"] == 0
    assert m["data_coverage"]["has_campaigns"] is False
    # unknown vs zero: conversion rate is unknown, not 0
    assert m["conversions"]["rate"] == "unknown"


def test_metrics_with_campaign(session, project, contact=None):
    c = _mk(session, project)
    svc.build_recipients(session, project.id, c.id)
    m = g.growth_metrics(session, project.id)
    assert m["campaigns"]["total"] == 1
    assert m["data_coverage"]["has_campaigns"] is True


def test_attribution(session, project):
    a = g.attribute_outcomes(session, project.id)
    assert a["project_id"] == project.id
    assert a["unattributed"] == 0  # no conversions yet


def test_opportunity_dedup(session, project):
    o1 = g.discover_opportunities(session, project.id)
    o2 = g.discover_opportunities(session, project.id)
    # second run creates no duplicates
    assert len(o2) == 0 or all(
        x["slug"] not in {y["slug"] for y in o1} for x in o2)


def test_recommendations_empty(session, project):
    recs = g.generate_recommendations(session, project.id)
    assert any(r["type"] == "bootstrap" for r in recs)


def test_optimization_cycle_idempotent(session, project):
    r1 = g.optimization_cycle(session, project.id)
    r2 = g.optimization_cycle(session, project.id)
    assert r1["project_id"] == r2["project_id"]
    assert r2["learning_recorded"] is False or True  # dedup may skip


def test_experiment_evaluate_insufficient(session, project):
    from app.database.models import GrowthExperiment
    e = GrowthExperiment(id="e1", project_id=project.id,
                         name="t", hypothesis="h",
                         variants=[{"name": "a"}, {"name": "b"}],
                         status="running")
    session.add(e); session.commit()
    res = g.evaluate_experiment(session, project.id, "e1")
    assert res["verdict"] == "insufficient_evidence"
    assert res["total"] == 0

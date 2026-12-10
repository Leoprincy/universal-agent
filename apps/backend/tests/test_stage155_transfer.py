"""Stage 15.5 — intelligent strategy transfer tests."""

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
    Project,
    ReusableKnowledgeItem,
    StrategyTransfer,
)
from app.services.knowledge import _dedup_key
from app.services.portfolio_governance import PortfolioGovernanceError
from app.services.strategy_transfer import TransferService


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
        name="t155-" + uuid.uuid4().hex[:8],
        slug="t155-" + uuid.uuid4().hex[:8],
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


def _validated(session, project, insight="Shared insight text"):
    rec = LearningRecord(
        project_id=project.id, title="L", insight=insight,
        status="validated", evidence_json={"e": 1},
    )
    session.add(rec)
    session.commit()
    session.add(ReusableKnowledgeItem(
        source_project_id=project.id, kind="learning", title="L",
        pattern=insight, status="validated", confidence=0.7,
        version=1, dedup_key=_dedup_key("learning", "learning_record", rec.id),
        provenance_json={"source_type": "learning_record",
                         "source_id": rec.id},
        evidence_json={"e": 1},
    ))
    session.commit()


def test_high_similarity_gets_recommendation(session):
    src = _project(session, name="src", category="saas",
                   target_audience="SMB founders")
    dst = _project(session, name="dst", category="saas",
                   target_audience="SMB founders")
    _validated(session, src)
    out = TransferService(session).analyze(src, dst, actor="default")
    t = out["transfer"]
    assert t["suitability"] >= 0.35
    assert t["recommendation"] is not None
    assert t["recommendation"]["expected_outcomes"]["label"].startswith("ESTIMATE")
    assert t["status"] == "proposed"
    assert t["evidence"]


def test_low_similarity_no_recommendation(session):
    src = _project(session, name="src", category="mobile_app",
                   target_audience="casual gamers",
                   owner="default")
    dst = _project(session, name="dst", category="other",
                   target_audience="cfo procurement",
                   owner="default")
    _validated(session, src)
    out = TransferService(session).analyze(src, dst, actor="default")
    t = out["transfer"]
    # incompatible models/audiences -> low suitability, no recommendation
    assert t["suitability"] < 0.35 or t["recommendation"] is None


def test_missing_evidence_blocks_recommendation(session):
    src = _project(session)
    dst = _project(session)
    out = TransferService(session).analyze(src, dst, actor="default")
    t = out["transfer"]
    assert t["recommendation"] is None
    with pytest.raises(PortfolioGovernanceError) as e:
        TransferService(session).set_status(
            t["id"], dst, status="approved", actor="rev")
    assert e.value.code == "insufficient_suitability"


def test_dedup_same_pair(session):
    src = _project(session)
    dst = _project(session)
    _validated(session, src)
    svc = TransferService(session)
    svc.analyze(src, dst, actor="default")
    out2 = svc.analyze(src, dst, actor="default")
    assert out2["deduplicated"] is True
    rows = session.scalars(select(StrategyTransfer)).all()
    assert len([r for r in rows if r.dest_project_id == dst.id]) == 1


def test_approval_gating(session):
    src = _project(session)
    dst = _project(session)
    _validated(session, src)
    svc = TransferService(session)
    t = svc.analyze(src, dst, actor="default")["transfer"]
    # reject requires reason
    with pytest.raises(PortfolioGovernanceError) as e:
        svc.set_status(t["id"], dst, status="rejected", actor="x")
    assert e.value.code == "reason_required"
    out = svc.set_status(
        t["id"], dst, status="approved", actor="human-reviewer")
    assert out["status"] == "approved"
    assert out["approved_by"] == "human-reviewer"
    # approved cannot go back to proposed
    with pytest.raises(PortfolioGovernanceError):
        svc.set_status(t["id"], dst, status="proposed", actor="x")


def test_cross_owner_forbidden(session):
    src = _project(session, owner="owner-a")
    dst = _project(session, owner="owner-b")
    with pytest.raises(PortfolioGovernanceError) as e:
        TransferService(session).analyze(src, dst, actor="x")
    assert e.value.code == "forbidden"


def test_same_project_rejected(session):
    p = _project(session)
    with pytest.raises(PortfolioGovernanceError):
        TransferService(session).analyze(p, p, actor="x")

"""Stage 15.2 — cross-product security & data boundaries tests.

Covers sharing policies, sanitized knowledge publishing, PII/credential
rejection, revocation, audit records, project isolation, worker/LLM
context isolation and malformed identifiers.
"""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="no test db")

from app.database.models import (
    PortfolioAccessAudit,
    PortfolioSharePolicy,
    PortfolioSharedKnowledge,
    Project,
)
from app.services.portfolio_governance import (
    PortfolioGovernanceError,
    PortfolioGovernanceService,
    _scan_payload,
    sanitize_text,
)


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
        name="p152-" + uuid.uuid4().hex[:8],
        slug="p152-" + uuid.uuid4().hex[:8],
        category="other",
        status="active",
        owner=owner,
    )
    defaults.update(kw)
    p = Project(**defaults)
    session.add(p)
    session.commit()
    return p


def _gov(session):
    return PortfolioGovernanceService(session)


def _enable(session, project, kinds=("insight",)):
    return _gov(session).set_policy(
        project, enabled=True, share_kinds=list(kinds), actor="default"
    )


def test_default_policy_is_disabled(session):
    p = _project(session)
    policy = _gov(session).get_policy(p, actor="default")
    assert policy["enabled"] is False
    assert policy["share_kinds"] == []
    assert policy["exists"] is False


def test_publish_blocked_without_policy(session):
    p = _project(session)
    with pytest.raises(PortfolioGovernanceError) as e:
        _gov(session).publish_knowledge(
            p, kind="insight", title="t", summary="s",
            payload=None, actor="default",
        )
    assert e.value.code == "sharing_disabled"


def test_publish_blocked_for_unshared_kind(session):
    p = _project(session)
    _enable(session, p, kinds=("insight",))
    with pytest.raises(PortfolioGovernanceError) as e:
        _gov(session).publish_knowledge(
            p, kind="metric", title="t", summary="s",
            payload=None, actor="default",
        )
    assert e.value.code == "kind_not_shared"


def test_publish_and_shared_feed(session):
    src = _project(session, name="src", slug="src-" + uuid.uuid4().hex[:6])
    _enable(session, src, kinds=("insight", "metric"))
    item = _gov(session).publish_knowledge(
        src, kind="insight", title="Pricing insight",
        summary="Annual plans convert better in this segment.",
        payload={"lift": 0.12}, actor="default",
    )
    session.commit()
    feed = _gov(session).shared_feed(actor_owner="default")
    ids = {i["id"] for i in feed["items"]}
    assert item["id"] in ids
    shared = next(i for i in feed["items"] if i["id"] == item["id"])
    assert shared["source_project_slug"] == src.slug
    assert shared["payload"] == {"lift": 0.12}


def test_disabled_policy_hides_knowledge(session):
    src = _project(session)
    _enable(session, src)
    item = _gov(session).publish_knowledge(
        src, kind="insight", title="t", summary="s",
        payload=None, actor="default",
    )
    session.commit()
    assert item["id"] in {
        i["id"] for i in _gov(session).shared_feed(actor_owner="default")["items"]
    }
    _gov(session).set_policy(
        src, enabled=False, share_kinds=[], actor="default"
    )
    session.commit()
    assert item["id"] not in {
        i["id"] for i in _gov(session).shared_feed(actor_owner="default")["items"]
    }


def test_pii_rejected_at_publish(session):
    src = _project(session)
    _enable(session, src)
    gov = _gov(session)
    for bad in (
        {"title": "Contact jane@example.com", "summary": "s"},
        {"title": "t", "summary": "Call +1 555 123 4567 now"},
        {"title": "t", "summary": "s",
         "payload": {"api_key": "sk-live-123"}},
        {"title": "t", "summary": "s",
         "payload": {"nested": {"password": "hunter2"}}},
        {"title": "t", "summary": "s",
         "payload": {"contact_email": "a@b.com"}},
        {"title": "t", "summary": "s",
         "payload": {"prospect_id": "abc-123"}},
    ):
        with pytest.raises(PortfolioGovernanceError) as e:
            gov.publish_knowledge(
                src, kind="insight",
                title=bad["title"], summary=bad["summary"],
                payload=bad.get("payload"), actor="default",
            )
        assert e.value.code == "sanitization_failed"
    session.rollback()
    # nothing persisted
    rows = session.scalars(
        select(PortfolioSharedKnowledge).where(
            PortfolioSharedKnowledge.project_id == src.id
        )
    ).all()
    assert rows == []


def test_sanitize_text_unit():
    assert sanitize_text("plain insight") == "plain insight"
    with pytest.raises(ValueError):
        sanitize_text("reach me at x@y.com")
    with pytest.raises(ValueError):
        sanitize_text("call 555-123-4567")
    with pytest.raises(ValueError):
        _scan_payload({"deep": [{"token": "abc"}]})


def test_revoke_removes_from_feed(session):
    src = _project(session)
    _enable(session, src)
    item = _gov(session).publish_knowledge(
        src, kind="insight", title="t", summary="s",
        payload=None, actor="default",
    )
    session.commit()
    _gov(session).revoke_knowledge(item["id"], src, actor="default")
    session.commit()
    feed_ids = {
        i["id"] for i in _gov(session).shared_feed(actor_owner="default")["items"]
    }
    assert item["id"] not in feed_ids
    # own list still shows it as revoked-excluded
    own = _gov(session).own_knowledge(src, actor="default")
    assert all(i["id"] != item["id"] for i in own["items"])


def test_revoke_foreign_project_rejected(session):
    src = _project(session)
    other = _project(session, owner="other-owner")
    _enable(session, src)
    item = _gov(session).publish_knowledge(
        src, kind="insight", title="t", summary="s",
        payload=None, actor="default",
    )
    session.commit()
    # simulate API-layer owner scoping: 'other' owner cannot resolve src project
    from app.core.errors import NotFoundError
    from app.services.project import ProjectService

    ps = ProjectService(session)
    with pytest.raises(NotFoundError):
        ps.get_project(src.id, owner="other-owner")
    with pytest.raises(PortfolioGovernanceError) as e:
        _gov(session).revoke_knowledge(item["id"], other, actor="other-owner")
    assert e.value.code == "not_found"


def test_audit_records_written(session):
    src = _project(session)
    _enable(session, src)
    _gov(session).publish_knowledge(
        src, kind="insight", title="audited", summary="s",
        payload=None, actor="default",
    )
    session.commit()
    trail = _gov(session).audit_trail(src, actor="default")
    actions = [a["action"] for a in trail["items"]]
    assert "policy_update" in actions
    assert "knowledge_publish" in actions
    assert "audit_read" in actions
    # feed read audits the source project
    _gov(session).shared_feed(actor_owner="default")
    session.commit()
    trail2 = _gov(session).audit_trail(src, actor="default")
    assert "knowledge_read_shared" in [a["action"] for a in trail2["items"]]


def test_profile_contains_no_private_records(session):
    """Capability profiles must never include CRM/contact/credential data."""
    from app.services.portfolio import PortfolioService

    p = _project(session, name="prof", slug="prof-" + uuid.uuid4().hex[:6])
    prof = PortfolioService(session).project_profile(p)
    blob = str(prof).lower()
    for forbidden in ("email", "phone", "password", "api_key", "token",
                      "contact_id", "prospect_id"):
        assert forbidden not in blob


def test_invalid_kind_and_malformed_inputs(session):
    src = _project(session)
    _enable(session, src)
    with pytest.raises(PortfolioGovernanceError) as e:
        _gov(session).set_policy(
            src, enabled=True, share_kinds=["everything"], actor="default"
        )
    assert e.value.code == "invalid_share_kinds"
    with pytest.raises(PortfolioGovernanceError) as e:
        _gov(session).publish_knowledge(
            src, kind="bogus", title="t", summary="s",
            payload=None, actor="default",
        )
    assert e.value.code == "invalid_kind"


def test_concurrent_policy_updates_last_write_wins(session):
    """Two sessions updating the same policy don't corrupt state."""
    src = _project(session)
    eng2 = create_engine(TEST_DB)
    S2 = sessionmaker(bind=eng2)
    s2 = S2()
    try:
        _gov(session).set_policy(
            src, enabled=True, share_kinds=["insight"], actor="a"
        )
        session.commit()
        _gov(s2).set_policy(
            src, enabled=True, share_kinds=["metric"], actor="b"
        )
        s2.commit()
        # reload in first session
        session.expire_all()
        policy = session.scalar(
            select(PortfolioSharePolicy).where(
                PortfolioSharePolicy.project_id == src.id
            )
        )
        assert policy is not None
        assert set(policy.share_kinds) == {"metric"}
    finally:
        s2.close()
        eng2.dispose()

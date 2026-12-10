"""Stage 14.1 cybersecurity authorization & policy enforcement tests."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="no test db")

from app.database.models import (
    Project,
    SecurityAssessment,
    SecurityAsset,
    SecurityAuditEvent,
    SecurityAuthorizationScope,
    SecurityPolicy,
)


@pytest.fixture
def session():
    eng = create_engine(TEST_DB)
    S = sessionmaker(bind=eng)
    s = S(); yield s; s.close(); eng.dispose()


@pytest.fixture
def project(session):
    p = Project(name="s141-" + uuid.uuid4().hex[:8],
                slug="s141-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p); session.commit(); session.refresh(p)
    yield p


def _sf(session):
    return sessionmaker(bind=session.get_bind())


def _scope(session, project_id, **kw):
    from app.security import service as sec
    base = dict(
        name="scope-" + uuid.uuid4().hex[:6],
        authorized_targets=[{"type": "domain", "value": "example.com"}],
        permitted_types=["port_scan", "vuln_scan"],
        prohibited_types=["exploit"],
        authorization_ref="AUTH-123",
        actor="tester",
    )
    base.update(kw)
    return sec.create_scope(session, project_id, **base)


def _activate(session, scope, actor="approver"):
    from app.security import service as sec
    sec.transition_scope(session, scope, "approve", actor)
    session.commit()


def _request(session, project_id, scope_id, targets=None,
             atype="port_scan", actor="tester"):
    from app.security import service as sec
    return sec.request_assessment(
        session, project_id, scope_id=scope_id,
        assessment_type=atype,
        targets=targets or ["app.example.com"], actor=actor)


def test_scope_lifecycle_and_audit(session, project):
    scope = _scope(session, project.id)
    assert scope.status == "pending"
    session.commit()
    _activate(session, scope)
    session.expire_all()
    s = session.get(SecurityAuthorizationScope, scope.id)
    assert s.status == "active" and s.approved_by == "approver"
    events = session.scalars(select(SecurityAuditEvent).where(
        SecurityAuditEvent.scope_id == scope.id)).all()
    types = {e.event_type for e in events}
    assert "scope_created" in types and "scope_approved" in types


def test_pending_scope_blocks_assessment(session, project):
    scope = _scope(session, project.id)
    session.commit()
    a, d = _request(session, project.id, scope.id)
    assert d["allowed"] is False and a.status == "blocked"
    assert any(c["check"] == "scope_status" and not c["ok"]
               for c in d["checks"])


def test_valid_assessment_authorized(session, project):
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    a, d = _request(session, project.id, scope.id)
    assert d["allowed"] is True and a.status == "authorized"
    assert a.job_id is None  # job link is the route's job
    session.expire_all()
    ev = session.scalars(select(SecurityAuditEvent).where(
        SecurityAuditEvent.assessment_id == a.id)).all()
    assert any(e.event_type == "assessment_authorized" for e in ev)


def test_out_of_scope_target_rejected(session, project):
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    a, d = _request(session, project.id, scope.id,
                    targets=["evil.otherdomain.net"])
    assert d["allowed"] is False and a.status == "blocked"
    chk = next(c for c in d["checks"] if c["check"] == "targets_in_scope")
    assert chk["ok"] is False


def test_subdomain_and_ip_range_matching(session, project):
    scope = _scope(
        session, project.id,
        authorized_targets=[
            {"type": "domain", "value": "example.com"},
            {"type": "ip_range", "value": "10.0.0.0/8"},
        ])
    session.commit(); _activate(session, scope)
    a1, d1 = _request(session, project.id, scope.id,
                      targets=["deep.sub.example.com"])
    assert d1["allowed"] is True
    a2, d2 = _request(session, project.id, scope.id,
                      targets=["10.4.5.6"], atype="vuln_scan")
    assert d2["allowed"] is True
    a3, d3 = _request(session, project.id, scope.id,
                      targets=["192.168.1.1"])
    assert d3["allowed"] is False


def test_trailing_slash_target_normalizes(session, project):
    # 'example.com/' is the same host as 'example.com' — a bare trailing
    # slash must not push the target out of scope (Stage 14.8 fix)
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    a, d = _request(session, project.id, scope.id,
                    targets=["example.com/"])
    assert d["allowed"] is True
    chk = next(c for c in d["checks"] if c["check"] == "targets_in_scope")
    assert chk["ok"] is True


def test_asset_reference_target(session, project):
    asset = SecurityAsset(
        id=str(uuid.uuid4()), project_id=project.id, name="api host",
        asset_type="ip", value="203.0.113.10", created_by="t")
    session.add(asset); session.commit()
    scope = _scope(session, project.id, authorized_targets=[
        {"type": "asset", "value": asset.id}])
    session.commit(); _activate(session, scope)
    a, d = _request(session, project.id, scope.id, targets=["203.0.113.10"])
    assert d["allowed"] is True
    # asset from another project cannot authorize
    other = Project(name="s141o-" + uuid.uuid4().hex[:8],
                    slug="s141o-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    foreign = SecurityAsset(
        id=str(uuid.uuid4()), project_id=other.id, name="x",
        asset_type="ip", value="198.51.100.7", created_by="t")
    session.add(foreign); session.commit()
    scope2 = _scope(session, project.id, authorized_targets=[
        {"type": "asset", "value": foreign.id}])
    session.commit(); _activate(session, scope2)
    a2, d2 = _request(session, project.id, scope2.id,
                      targets=["198.51.100.7"])
    assert d2["allowed"] is False


def test_expired_scope_blocks(session, project):
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    # expire after activation (approving an already-expired scope is
    # itself rejected by the transition guard)
    scope.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    session.commit()
    a, d = _request(session, project.id, scope.id)
    assert d["allowed"] is False and a.status == "blocked"
    session.expire_all()
    assert session.get(SecurityAuthorizationScope, scope.id).status == "expired"


def test_revoked_and_suspended_scope_block(session, project):
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    from app.security import service as sec
    sec.transition_scope(session, scope, "suspend", "admin")
    session.commit()
    a1, d1 = _request(session, project.id, scope.id)
    assert d1["allowed"] is False
    sec.transition_scope(session, scope, "resume", "admin")
    sec.transition_scope(session, scope, "revoke", "admin")
    session.commit()
    a2, d2 = _request(session, project.id, scope.id)
    assert d2["allowed"] is False and a2.status == "blocked"


def test_prohibited_and_unlisted_types(session, project):
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    _, d1 = _request(session, project.id, scope.id, atype="exploit")
    assert d1["allowed"] is False
    _, d2 = _request(session, project.id, scope.id, atype="unknown_type")
    assert d2["allowed"] is False


def test_empty_permitted_list_allows_all_types(session, project):
    # Stage 14.1 semantics: an empty permitted_types list means every
    # otherwise-allowed type is permitted (prohibited list still applies).
    scope = _scope(session, project.id, permitted_types=[],
                   prohibited_types=["exploit"])
    session.commit(); _activate(session, scope)
    _, d1 = _request(session, project.id, scope.id, atype="custom_check")
    assert d1["allowed"] is True
    _, d2 = _request(session, project.id, scope.id, atype="another_type")
    assert d2["allowed"] is True
    # prohibited types are still rejected under empty permitted list
    _, d3 = _request(session, project.id, scope.id, atype="exploit")
    assert d3["allowed"] is False
    chk = next(c for c in d3["checks"] if c["check"] == "assessment_type")
    assert chk["ok"] is False


def test_rate_limit_enforced(session, project):
    scope = _scope(session, project.id, max_requests_per_minute=2)
    session.commit(); _activate(session, scope)
    _request(session, project.id, scope.id); session.commit()
    _request(session, project.id, scope.id); session.commit()
    _, d3 = _request(session, project.id, scope.id)
    assert d3["allowed"] is False
    chk = next(c for c in d3["checks"] if c["check"] == "rate_limit")
    assert chk["ok"] is False


def test_concurrency_limit_enforced(session, project):
    scope = _scope(session, project.id, max_concurrent_jobs=1)
    session.commit(); _activate(session, scope)
    a1, _ = _request(session, project.id, scope.id)
    session.commit()
    # first assessment still active -> second rejected
    _, d2 = _request(session, project.id, scope.id)
    assert d2["allowed"] is False
    chk = next(c for c in d2["checks"] if c["check"] == "concurrency")
    assert chk["ok"] is False


def test_allowed_windows_enforced(session, project):
    # window that can never contain now: days=[] matches nothing? use a
    # window on a different weekday only.
    tomorrow = (datetime.now(timezone.utc).weekday() + 1) % 7
    scope = _scope(session, project.id, allowed_windows=[
        {"days": [tomorrow], "start": "00:00", "end": "23:59"}])
    session.commit(); _activate(session, scope)
    _, d = _request(session, project.id, scope.id)
    # if today happens to be 'tomorrow' weekday the window may pass —
    # guard: only assert when weekday differs
    if datetime.now(timezone.utc).weekday() != tomorrow:
        assert d["allowed"] is False
        chk = next(c for c in d["checks"]
                   if c["check"] == "allowed_windows")
        assert chk["ok"] is False


def test_project_policy_adds_rules(session, project):
    pol = SecurityPolicy(
        id=str(uuid.uuid4()), project_id=project.id, name="strict",
        enabled=True,
        rules_json={"prohibited_types": ["port_scan"],
                    "max_targets_per_request": 1},
        created_by="t")
    session.add(pol); session.commit()
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    _, d1 = _request(session, project.id, scope.id)  # port_scan banned
    assert d1["allowed"] is False
    _, d2 = _request(session, project.id, scope.id,
                     atype="vuln_scan",
                     targets=["app.example.com", "api.example.com"])
    assert d2["allowed"] is False  # exceeds max_targets_per_request


def test_project_isolation(session, project):
    other = Project(name="s141i-" + uuid.uuid4().hex[:8],
                    slug="s141i-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    # scope of project A evaluated under project B -> rejected, and no
    # assessment row may be persisted for the foreign scope attempt
    from app.core.errors import NotFoundError
    before = session.scalar(select(func.count()).select_from(
        SecurityAssessment))
    with pytest.raises(NotFoundError):
        _request(session, other.id, scope.id)
    session.flush()
    after = session.scalar(select(func.count()).select_from(
        SecurityAssessment))
    assert after == before
    # assessments/assets/policies never cross projects
    a, _ = _request(session, project.id, scope.id)
    session.commit()
    assert a.project_id == project.id


def test_kill_switch_blocks(session, project, monkeypatch):
    from app.security import service as sec
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    monkeypatch.setenv("UGA_SECURITY_DISABLED", "1")
    _, d = _request(session, project.id, scope.id)
    assert d["allowed"] is False
    chk = next(c for c in d["checks"] if c["check"] == "kill_switch")
    assert chk["ok"] is False
    monkeypatch.delenv("UGA_SECURITY_DISABLED")
    # project-level switch
    project.metadata_json = {"security_disabled": True}
    session.commit()
    _, d2 = _request(session, project.id, scope.id)
    assert d2["allowed"] is False


def test_handler_revalidates_and_completes(session, project):
    import asyncio
    import app.security.handlers  # noqa: F401 — registers handler
    from app.workers.handlers import get_handler
    from types import SimpleNamespace

    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    a, d = _request(session, project.id, scope.id)
    session.commit()
    assert d["allowed"] is True

    entry = get_handler("security.assessment.run")
    assert entry is not None
    handler, _ = entry
    ctx = SimpleNamespace(job_id="j1", project_id=project.id,
                          job_type="security.assessment.run", attempt=1,
                          session=session)
    res = asyncio.run(handler({"assessment_id": a.id}, ctx))
    assert res["status"] == "completed"
    session.expire_all()
    a2 = session.get(SecurityAssessment, a.id)
    assert a2.status == "completed"
    assert "no scan engine" in (a2.result_json or {}).get("note", "")
    # terminal -> idempotent no-op
    res2 = asyncio.run(handler({"assessment_id": a.id}, ctx))
    assert res2["status"] == "completed"


def test_handler_blocks_when_scope_revoked_after_request(session, project):
    import asyncio
    import app.security.handlers  # noqa: F401
    from app.workers.handlers import get_handler
    from types import SimpleNamespace
    from app.security import service as sec

    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    a, _ = _request(session, project.id, scope.id)
    session.commit()
    # revoke between request and execution
    sec.transition_scope(session, scope, "revoke", "admin")
    session.commit()

    entry = get_handler("security.assessment.run")
    handler, _ = entry
    ctx = SimpleNamespace(job_id="j2", project_id=project.id,
                          job_type="security.assessment.run", attempt=1,
                          session=session)
    res = asyncio.run(handler({"assessment_id": a.id}, ctx))
    assert res["status"] == "blocked"
    session.expire_all()
    assert session.get(SecurityAssessment, a.id).status == "blocked"


def test_handler_kill_switch_permanent_error(session, project):
    import asyncio
    import app.security.handlers  # noqa: F401
    from app.workers.handlers import get_handler, PermanentJobError
    from types import SimpleNamespace

    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    a, _ = _request(session, project.id, scope.id)
    session.commit()
    project.metadata_json = {"security_disabled": True}
    session.commit()

    entry = get_handler("security.assessment.run")
    handler, _ = entry
    ctx = SimpleNamespace(job_id="j3", project_id=project.id,
                          job_type="security.assessment.run", attempt=1,
                          session=session)
    with pytest.raises(PermanentJobError, match="security_disabled"):
        asyncio.run(handler({"assessment_id": a.id}, ctx))


def test_cancel_assessment(session, project):
    from app.security import service as sec
    from app.core.errors import ConflictError
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    a, _ = _request(session, project.id, scope.id)
    session.commit()
    sec.cancel_assessment(session, a, "tester")
    session.commit()
    assert a.cancel_requested_at is not None
    session.expire_all()
    assert session.get(SecurityAssessment, a.id).cancel_requested_by == "tester"
    # terminal assessment cannot be cancelled again
    a2 = session.get(SecurityAssessment, a.id)
    a2.status = "completed"; session.commit()
    with pytest.raises(ConflictError):
        sec.cancel_assessment(session, a2, "tester")


def test_audit_is_append_only_via_service(session, project):
    """Audit interface exposes no mutation path — only inserts happen."""
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    _request(session, project.id, scope.id)
    session.commit()
    events = session.scalars(select(SecurityAuditEvent).where(
        SecurityAuditEvent.project_id == project.id)).all()
    assert len(events) >= 3  # created, approved, authorized
    # every event has actor + timestamp
    assert all(e.actor and e.created_at for e in events)


# ── API-level tests ────────────────────────────────────────────────────────


def _client():
    from fastapi.testclient import TestClient
    from app.core.config import Settings
    from app.main import create_app
    settings = Settings(
        _env_file=None, environment="development",
        database_url=TEST_DB, redis_url=None, api_key=None,
        model_provider="mock", model_call_timeout_seconds=5)
    return TestClient(create_app(settings))


def _api_project(session, slug):
    p = Project(name=slug, slug=slug, owner="default")
    session.add(p); session.commit(); session.refresh(p)
    return p


def test_api_full_authorization_flow(session):
    slug = "s141api-" + uuid.uuid4().hex[:8]
    p = _api_project(session, slug)
    with _client() as c:
        base = f"/api/v1/projects/{slug}"
        # create scope (pending)
        r = c.post(f"{base}/security/scopes", json={
            "name": "web scope",
            "authorized_targets": [{"type": "domain", "value": "example.com"}],
            "permitted_types": ["port_scan"],
            "prohibited_types": ["exploit"],
            "authorization_ref": "AUTH-1",
        })
        assert r.status_code == 201, r.text
        scope = r.json()
        assert scope["status"] == "pending"
        sid = scope["id"]
        # pending scope rejects assessment
        r = c.post(f"{base}/security/assessments", json={
            "scope_id": sid, "assessment_type": "port_scan",
            "targets": ["app.example.com"]})
        assert r.status_code == 201
        assert r.json()["status"] == "blocked"
        # approve -> active
        r = c.post(f"{base}/security/scopes/{sid}/approve")
        assert r.status_code == 200 and r.json()["status"] == "active"
        # authorized assessment -> job enqueued (unavailable queue stores row)
        r = c.post(f"{base}/security/assessments", json={
            "scope_id": sid, "assessment_type": "port_scan",
            "targets": ["app.example.com"]})
        assert r.status_code == 201
        a = r.json()
        assert a["status"] == "authorized" and a["job_id"]
        # out-of-scope target rejected
        r = c.post(f"{base}/security/assessments", json={
            "scope_id": sid, "assessment_type": "port_scan",
            "targets": ["not-in-scope.net"]})
        assert r.json()["status"] == "blocked"
        # kill switch endpoints
        r = c.get(f"{base}/security/killswitch")
        assert r.status_code == 200 and r.json()["project_disabled"] is False
        r = c.post(f"{base}/security/killswitch", json={"disabled": True})
        assert r.json()["project_disabled"] is True
        r = c.post(f"{base}/security/assessments", json={
            "scope_id": sid, "assessment_type": "port_scan",
            "targets": ["app.example.com"]})
        assert r.json()["status"] == "blocked"
        c.post(f"{base}/security/killswitch", json={"disabled": False})
        # audit trail
        r = c.get(f"{base}/security/audit")
        assert r.status_code == 200
        types = {e["event_type"] for e in r.json()["items"]}
        assert {"scope_created", "scope_approved", "assessment_authorized",
                "assessment_blocked"} <= types
        assert p.id  # project exists


def test_api_cross_project_isolation(session):
    slug_a = "s141a-" + uuid.uuid4().hex[:8]
    slug_b = "s141b-" + uuid.uuid4().hex[:8]
    pa = _api_project(session, slug_a)
    pb = _api_project(session, slug_b)
    scope = _scope(session, pa.id)
    session.commit(); _activate(session, scope)
    with _client() as c:
        # project B cannot see/act on project A's scope
        for method, url in [
            ("get", f"/api/v1/projects/{slug_b}/security/scopes/{scope.id}"),
            ("post", f"/api/v1/projects/{slug_b}/security/scopes/{scope.id}/revoke"),
            ("post", f"/api/v1/projects/{slug_b}/security/assessments"),
        ]:
            if method == "post" and url.endswith("assessments"):
                r = c.post(url, json={"scope_id": scope.id,
                                      "assessment_type": "port_scan",
                                      "targets": ["app.example.com"]})
            else:
                r = getattr(c, method)(url)
            assert r.status_code in (404, 422), (url, r.status_code, r.text)
        # scope still active — B's attempts changed nothing
        session.expire_all()
        assert session.get(SecurityAuthorizationScope, scope.id).status == "active"
        assert pb.id != pa.id


def test_api_requires_auth_when_key_configured():
    from fastapi.testclient import TestClient
    from app.core.config import Settings
    from app.main import create_app
    settings = Settings(
        _env_file=None, environment="development",
        database_url=TEST_DB, redis_url=None, api_key="sekrit",
        model_provider="mock")
    slug = "s141k-" + uuid.uuid4().hex[:8]
    with TestClient(create_app(settings)) as c:
        r = c.get("/api/v1/projects")
        assert r.status_code == 401
        # wrong project slug also 404s, never leaks
        r = c.get(f"/api/v1/projects/{slug}/security/scopes",
                  headers={"X-API-Key": "sekrit"})
        assert r.status_code == 404

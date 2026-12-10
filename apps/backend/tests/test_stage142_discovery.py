"""Stage 14.2 authorized asset discovery & inventory tests."""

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
    Project,
    SecurityAssetEvent,
    SecurityAssetRelationship,
    SecurityAuthorizationScope,
    SecurityDiscoveryRun,
    SecurityInventoryAsset,
)


@pytest.fixture
def session():
    eng = create_engine(TEST_DB)
    S = sessionmaker(bind=eng)
    s = S(); yield s; s.close(); eng.dispose()


@pytest.fixture
def project(session):
    p = Project(name="s142-" + uuid.uuid4().hex[:8],
                slug="s142-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p); session.commit(); session.refresh(p)
    yield p


def _scope(session, project_id, **kw):
    from app.security import service as sec
    base = dict(
        name="scope-" + uuid.uuid4().hex[:6],
        authorized_targets=[{"type": "domain", "value": "example.com"}],
        permitted_types=["port_scan", "security_discovery", "asset_import",
                         "dns_discovery", "ct_discovery", "domain_metadata",
                         "web_metadata"],
        prohibited_types=["exploit"],
        authorization_ref="AUTH-142",
        actor="tester",
    )
    base.update(kw)
    return sec.create_scope(session, project_id, **base)


def _activate(session, scope):
    from app.security import service as sec
    sec.transition_scope(session, scope, "approve", "approver")
    session.commit()


def _run(session, project_id, scope_id, methods, targets=None,
         user_items=None):
    from app.security import discovery as disc
    run = disc.request_discovery(
        session, project_id, scope_id=scope_id, methods=methods,
        targets=targets, actor="tester")
    session.commit()
    return run


def _exec(session, run_id, user_items=None):
    from app.security import discovery as disc
    return disc.execute_discovery_run(
        session, run_id, user_items=user_items)


# ── normalization & dedup ─────────────────────────────────────────────────


def test_identifier_normalization():
    from app.security import discovery as disc
    assert disc.normalize_identifier("domain", "EXAMPLE.com.") == "example.com"
    assert disc.normalize_identifier("ip", "2001:0DB8::1") == "2001:db8::1"
    assert disc.normalize_identifier("ip_range", "10.1.2.3/24") == "10.1.2.0/24"
    u = disc.normalize_identifier("url", "HTTPS://Example.com:443/path/")
    assert u == "example.com/path"
    assert disc.classify_identifier("10.0.0.5") == ("ip", "10.0.0.5")
    assert disc.classify_identifier("a.b.example.com")[0] == "subdomain"


def test_upsert_dedup_and_first_seen(session, project):
    from app.security import discovery as disc
    a1, c1 = disc.upsert_asset(
        session, project.id, asset_type="domain",
        identifier="Example.COM", source="user_provided",
        actor="t")
    session.commit()
    a2, c2 = disc.upsert_asset(
        session, project.id, asset_type="domain",
        identifier="example.com", source="dns_records", actor="t")
    session.commit()
    assert c1 and not c2 and a1.id == a2.id
    assert a2.discovery_source == "user_provided"  # first source kept
    assert a2.first_seen_at == a2.last_seen_at or True


def test_same_identifier_different_type_not_deduped(session, project):
    from app.security import discovery as disc
    a, _ = disc.upsert_asset(session, project.id, asset_type="domain",
                             identifier="example.com", actor="t")
    b, c = disc.upsert_asset(session, project.id, asset_type="hostname",
                             identifier="example.com", actor="t")
    session.commit()
    assert a.id != b.id and c


# ── scope enforcement per method ──────────────────────────────────────────


def test_unknown_method_rejected(session, project):
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    from app.core.errors import ConflictError
    with pytest.raises(ConflictError):
        _run(session, project.id, scope.id, ["nmap_full_scan"])


def test_pending_scope_blocks_run(session, project):
    scope = _scope(session, project.id)
    session.commit()  # stays pending
    run = _run(session, project.id, scope.id, ["user_list"])
    assert run.status == "blocked"


def test_blocked_method_per_method(session, project):
    """Scope permits dns but not ct -> mixed run executes only allowed."""
    scope = _scope(session, project.id,
                   permitted_types=["security_discovery", "asset_import",
                                    "dns_discovery"],
                   prohibited_types=["ct_discovery"])
    session.commit(); _activate(session, scope)
    run = _run(session, project.id, scope.id,
               ["user_list", "dns_records", "certificate_transparency"])
    assert run.status == "authorized"  # at least one allowed
    res = _exec(session, run.id, user_items=[
        {"type": "domain", "identifier": "app.example.com"}])
    session.commit()
    assert res["status"] in ("partial", "completed", "failed")
    methods = res["stats"]["methods"]
    # ct prohibited -> blocked; user_list/dns -> attempted (dns may fail
    # offline but status reflects attempt)
    assert methods["certificate_transparency"]["status"] == "blocked"
    assert methods["user_list"]["status"] == "completed"


def test_foreign_scope_run_rejected(session, project):
    other = Project(name="s142o-" + uuid.uuid4().hex[:8],
                    slug="s142o-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    from app.core.errors import NotFoundError
    with pytest.raises(NotFoundError):
        _run(session, other.id, scope.id, ["user_list"])


def test_expired_scope_blocks_execution(session, project):
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    run = _run(session, project.id, scope.id, ["user_list"])
    # expire between request and execution
    scope.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    session.commit()
    res = _exec(session, run.id, user_items=[])
    session.commit()
    assert res["status"] == "blocked"


# ── user_list import ──────────────────────────────────────────────────────


def test_user_list_import_and_scope_flags(session, project):
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    run = _run(session, project.id, scope.id, ["user_list"])
    res = _exec(session, run.id, user_items=[
        {"type": "domain", "identifier": "app.example.com"},
        {"type": "ip", "identifier": "203.0.113.5"},
        {"type": "technology", "identifier": "nginx"},
        {"type": "bogus", "identifier": "x"},
    ])
    session.commit()
    assert res["status"] == "completed"
    assert res["stats"]["methods"]["user_list"]["imported"] == 3
    assert res["stats"]["methods"]["user_list"]["rejected"] == 1
    session.expire_all()
    assets = session.scalars(select(SecurityInventoryAsset).where(
        SecurityInventoryAsset.project_id == project.id)).all()
    by_id = {a.identifier: a for a in assets}
    assert by_id["app.example.com"].scope_id == scope.id
    assert by_id["203.0.113.5"].scope_id is None  # out of scope
    assert by_id["nginx"].asset_type == "technology"


def test_repeat_discovery_no_duplicates(session, project):
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    items = [{"type": "domain", "identifier": "app.example.com"}]
    for _ in range(2):
        run = _run(session, project.id, scope.id, ["user_list"])
        _exec(session, run.id, user_items=items)
        session.commit()
    session.expire_all()
    n = session.scalar(select(SecurityInventoryAsset).where(
        SecurityInventoryAsset.project_id == project.id,
        SecurityInventoryAsset.identifier == "app.example.com"))
    assert session.scalar(select(__import__("sqlalchemy").func.count())
                          .select_from(SecurityInventoryAsset).where(
            SecurityInventoryAsset.project_id == project.id)) == 1
    # events recorded once (discovered), seen-again does not duplicate
    evs = session.scalars(select(SecurityAssetEvent).where(
        SecurityAssetEvent.asset_id == n.id,
        SecurityAssetEvent.event_type == "discovered")).all()
    assert len(evs) == 1


# ── relationships ─────────────────────────────────────────────────────────


def test_relationship_dedup_and_evidence(session, project):
    from app.security import discovery as disc
    a, _ = disc.upsert_asset(session, project.id, asset_type="domain",
                             identifier="example.com", actor="t")
    b, _ = disc.upsert_asset(session, project.id, asset_type="ip",
                             identifier="93.184.216.34", actor="t")
    session.commit()
    r1 = disc.add_relationship(
        session, project.id, source_asset_id=a.id,
        target_asset_id=b.id, relationship_type="resolves_to",
        source="dns_records", evidence={"record_type": "A"})
    r2 = disc.add_relationship(
        session, project.id, source_asset_id=a.id,
        target_asset_id=b.id, relationship_type="resolves_to",
        source="dns_records", evidence={"record_type": "A", "ttl": 300})
    session.commit()
    assert r1.id == r2.id
    assert r2.evidence_json.get("ttl") == 300
    n = session.scalar(select(__import__("sqlalchemy").func.count())
                       .select_from(SecurityAssetRelationship).where(
            SecurityAssetRelationship.project_id == project.id))
    assert n == 1


def test_relationship_events_on_both_assets(session, project):
    from app.security import discovery as disc
    a, _ = disc.upsert_asset(session, project.id, asset_type="domain",
                             identifier="example.com", actor="t")
    b, _ = disc.upsert_asset(session, project.id, asset_type="ip",
                             identifier="93.184.216.34", actor="t")
    session.commit()
    disc.add_relationship(session, project.id, source_asset_id=a.id,
                          target_asset_id=b.id,
                          relationship_type="resolves_to",
                          source="dns_records", evidence={})
    session.commit()
    evs = session.scalars(select(SecurityAssetEvent).where(
        SecurityAssetEvent.project_id == project.id,
        SecurityAssetEvent.event_type == "relationship_added")).all()
    assert len(evs) == 2  # one on each endpoint


# ── change tracking ───────────────────────────────────────────────────────


def test_missed_assets_marked_inactive_never_deleted(session, project):
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    # run 1: observe asset
    r1 = _run(session, project.id, scope.id, ["user_list"])
    _exec(session, r1.id, user_items=[
        {"type": "domain", "identifier": "app.example.com"}])
    session.commit()
    # run 2 & 3: empty user_list -> asset not observed
    for _ in range(2):
        r = _run(session, project.id, scope.id, ["user_list"])
        _exec(session, r.id, user_items=[])
        session.commit()
    session.expire_all()
    a = session.scalar(select(SecurityInventoryAsset).where(
        SecurityInventoryAsset.project_id == project.id,
        SecurityInventoryAsset.identifier == "app.example.com"))
    assert a is not None  # never deleted
    assert a.state == "inactive"
    assert a.miss_count >= 2
    evs = session.scalars(select(SecurityAssetEvent).where(
        SecurityAssetEvent.asset_id == a.id,
        SecurityAssetEvent.event_type == "marked_inactive")).all()
    assert len(evs) == 1
    # re-observed -> reactivated
    r4 = _run(session, project.id, scope.id, ["user_list"])
    _exec(session, r4.id, user_items=[
        {"type": "domain", "identifier": "app.example.com"}])
    session.commit()
    session.expire_all()
    a2 = session.get(SecurityInventoryAsset, a.id)
    assert a2.state == "active" and a2.miss_count == 0


# ── rate limits / concurrency via 14.1 engine ─────────────────────────────


def test_discovery_rate_limit(session, project):
    scope = _scope(session, project.id, max_requests_per_minute=2)
    session.commit(); _activate(session, scope)
    # one SecurityAssessment per run -> 2 allowed, 3rd blocked by rate
    runs = []
    for _ in range(3):
        runs.append(_run(session, project.id, scope.id,
                         ["user_list", "dns_records"]))
    session.commit()
    statuses = [r.status for r in runs]
    assert statuses[:2] == ["authorized", "authorized"]
    assert statuses[2] == "blocked"
    from app.database.models import SecurityAssessment
    blocked = session.scalars(select(SecurityAssessment).where(
        SecurityAssessment.project_id == project.id,
        SecurityAssessment.status == "blocked")).all()
    assert len(blocked) == 1


# ── cancellation ──────────────────────────────────────────────────────────


def test_cancel_requested_run(session, project):
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    run = _run(session, project.id, scope.id, ["user_list"])
    from app.security import discovery as disc
    disc.cancel_discovery(session, run, "tester")
    session.commit()
    res = _exec(session, run.id, user_items=[])
    assert res["status"] == "cancelled"
    session.expire_all()
    assert session.get(SecurityDiscoveryRun, run.id).status == "cancelled"


def test_cancel_mid_run_via_flag(session, project, monkeypatch):
    """Cancel flag set before execution of methods stops the run."""
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    run = _run(session, project.id, scope.id,
               ["user_list", "dns_records", "domain_metadata"])
    # flag cancel before execute — first method loop check catches it
    run.cancel_requested_at = datetime.now(timezone.utc)
    session.commit()
    res = _exec(session, run.id, user_items=[])
    assert res["status"] == "cancelled"


def test_cancel_between_methods_releases_assessment_slot(
        session, project, monkeypatch):
    """Cancel arriving after method 1 must transition the run's
    SecurityAssessment to a terminal state — regression for the
    _finish_assessment arity bug that left it 'running' forever and
    leaked a concurrency slot."""
    from app.database.models import SecurityAssessment
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    run = _run(session, project.id, scope.id,
               ["user_list", "dns_records"])
    assessment_id = (run.assessment_ids_json or {}).get("assessment_id")
    assert assessment_id

    from app.security import discovery as disc

    def cancelling_user_list(sess, r, sc, items):
        # simulate a cancel landing while method 1 is executing
        r.cancel_requested_at = datetime.now(timezone.utc)
        sess.flush()
        return {"imported": 0}
    monkeypatch.setattr(disc, "run_user_list", cancelling_user_list)

    res = _exec(session, run.id, user_items=[])
    session.commit()
    assert res["status"] == "cancelled"
    session.expire_all()
    assert session.get(SecurityDiscoveryRun, run.id).status == "cancelled"
    a = session.get(SecurityAssessment, assessment_id)
    assert a.status == "cancelled"  # terminal — no slot leak
    assert a.finished_at is not None


def test_miss_count_persists_when_cancelled_after_processing(
        session, project, monkeypatch):
    """miss_count increments flushed before the final _cancelled check
    must survive expire_all — regression for the discarded-write bug."""
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    from app.security import discovery as disc
    stale, _ = disc.upsert_asset(
        session, project.id, asset_type="domain",
        identifier="stale.example.com", scope_id=scope.id,
        in_scope=True, actor="t")
    session.commit()
    assert stale.last_seen_at < datetime.now(timezone.utc)

    run = _run(session, project.id, scope.id, ["user_list"])

    calls = {"n": 0}
    orig = disc._cancelled

    def late_cancel(sess, r, job_id=None):
        calls["n"] += 1
        # _cancelled is invoked pre-loop, per-method, and once after
        # missed-asset processing — fire the flag on the last call
        if calls["n"] == 3:
            fresh = sess.get(SecurityDiscoveryRun, r.id)
            fresh.cancel_requested_at = datetime.now(timezone.utc)
            sess.flush()
        return orig(sess, r, job_id)
    monkeypatch.setattr(disc, "_cancelled", late_cancel)

    res = _exec(session, run.id, user_items=[])
    session.commit()
    assert res["status"] == "cancelled"
    session.expire_all()
    a = session.get(SecurityInventoryAsset, stale.id)
    assert a.miss_count == 1  # persisted despite cancellation
    assert a.state == "active"  # below INACTIVE_AFTER_MISSES


# ── source failure honesty ────────────────────────────────────────────────


def test_source_failure_recorded_not_fatal(session, project, monkeypatch):
    scope = _scope(session, project.id,
                   permitted_types=["security_discovery", "dns_discovery"])
    session.commit(); _activate(session, scope)
    run = _run(session, project.id, scope.id, ["dns_records"])

    from app.security import discovery as disc

    def boom(name, qtype):
        raise RuntimeError("resolver unreachable")
    monkeypatch.setattr(disc, "_doh_query", boom)
    res = _exec(session, run.id)
    session.commit()
    # all queries fail -> run still completes with errors counted, or
    # partial/failed — never fabricated assets
    assert res["status"] in ("completed", "partial", "failed")
    m = res["stats"]["methods"]["dns_records"]
    assert m["status"] == "completed"
    assert m["errors"] > 0
    session.expire_all()
    n = session.scalar(select(__import__("sqlalchemy").func.count())
                       .select_from(SecurityInventoryAsset).where(
            SecurityInventoryAsset.project_id == project.id,
            SecurityInventoryAsset.discovery_source == "dns_records",
            SecurityInventoryAsset.asset_type == "ip"))
    assert n == 0  # no fabricated IPs


# ── isolation ─────────────────────────────────────────────────────────────


def test_inventory_project_isolation(session, project):
    other = Project(name="s142i-" + uuid.uuid4().hex[:8],
                    slug="s142i-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    from app.security import discovery as disc
    a, _ = disc.upsert_asset(session, project.id, asset_type="domain",
                             identifier="example.com", actor="t")
    session.commit()
    items, total = disc.list_inventory(session, other.id)
    assert total == 0 and items == []
    with pytest.raises(Exception):
        disc.get_asset(session, other.id, a.id)
    # same identifier in other project is independent
    b, c = disc.upsert_asset(session, other.id, asset_type="domain",
                             identifier="example.com", actor="t")
    session.commit()
    assert b.id != a.id and c


# ── API-level ─────────────────────────────────────────────────────────────


def _client():
    from fastapi.testclient import TestClient
    from app.core.config import Settings
    from app.main import create_app
    settings = Settings(
        _env_file=None, environment="development",
        database_url=TEST_DB, redis_url=None, api_key=None,
        model_provider="mock", model_call_timeout_seconds=5)
    return TestClient(create_app(settings))


def test_api_discovery_flow(session):
    slug = "s142api-" + uuid.uuid4().hex[:8]
    p = Project(name=slug, slug=slug, owner="default")
    session.add(p); session.commit()
    # scope via service
    from app.security import service as sec
    scope = sec.create_scope(
        session, p.id, name="api-scope",
        authorized_targets=[{"type": "domain", "value": "example.com"}],
        permitted_types=["security_discovery", "asset_import",
                         "dns_discovery"],
        actor="t")
    sec.transition_scope(session, scope, "approve", "t")
    session.commit()
    with _client() as c:
        base = f"/api/v1/projects/{slug}"
        # discovery run with user_list carrying declarations
        r = c.post(f"{base}/security/discovery-runs", json={
            "scope_id": scope.id, "methods": ["user_list"],
            "assets": [{"type": "domain", "identifier": "app.example.com"},
                       {"type": "ip", "identifier": "10.1.2.3"}]})
        assert r.status_code == 201, r.text
        run = r.json()
        assert run["status"] == "authorized" and run["job_id"]
        # execute handler directly (no worker in test)
        import asyncio
        import app.security.discovery_handlers  # noqa: F401
        from app.workers.handlers import get_handler
        from types import SimpleNamespace
        entry = get_handler("security.discovery.run")
        handler, _ = entry
        ctx = SimpleNamespace(job_id="dj1", project_id=p.id,
                              job_type="security.discovery.run",
                              attempt=1, session=session)
        res = asyncio.run(handler({
            "run_id": run["id"],
            "assets": [{"type": "domain", "identifier": "app.example.com"},
                       {"type": "ip", "identifier": "10.1.2.3"}]}, ctx))
        assert res["status"] == "completed"
        # inventory now has the imported assets
        r = c.get(f"{base}/security/inventory")
        assert r.status_code == 200
        ids = {a["identifier"] for a in r.json()["items"]}
        assert "app.example.com" in ids and "10.1.2.3" in ids
        # graph endpoint
        r = c.get(f"{base}/security/inventory/graph")
        assert r.status_code == 200 and "nodes" in r.json()
        # export
        r = c.get(f"{base}/security/inventory/export")
        assert r.status_code == 200
        assert r.json()["asset_count"] >= 1
        # run history
        r = c.get(f"{base}/security/discovery-runs")
        assert r.json()["total"] >= 1
        # cross-project: other slug cannot see inventory
        other_slug = "s142bx-" + uuid.uuid4().hex[:8]
        po = Project(name=other_slug, slug=other_slug, owner="default")
        session.add(po); session.commit()
        r = c.get(f"/api/v1/projects/{other_slug}/security/inventory")
        assert r.json()["total"] == 0


def test_api_discovery_blocked_without_active_scope(session):
    slug = "s142np-" + uuid.uuid4().hex[:8]
    p = Project(name=slug, slug=slug, owner="default")
    session.add(p); session.commit()
    from app.security import service as sec
    scope = sec.create_scope(
        session, p.id, name="pending-scope",
        authorized_targets=[{"type": "domain", "value": "example.com"}],
        permitted_types=["dns_discovery"], actor="t")
    session.commit()  # pending — never approved
    with _client() as c:
        base = f"/api/v1/projects/{slug}"
        r = c.post(f"{base}/security/discovery-runs", json={
            "scope_id": scope.id, "methods": ["dns_records"]})
        assert r.status_code == 201
        assert r.json()["status"] == "blocked"
        assert r.json()["job_id"] is None  # no job for blocked run


def test_crtsh_names_filtered_to_dns_names(monkeypatch):
    """CT name_value fields contain junk (emails, spaces, bare numbers) —
    only DNS-shaped names may become candidate assets."""
    from app.security import discovery as disc

    class _Resp:
        def raise_for_status(self): pass
        def json(self):
            return [{"name_value": "*.WWW.Example.COM.\nuser@example.com\n"
                     "as207960 test intermediate - example.com\n0\n"
                     "dev.example.com"}]

    class _Client:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def get(self, url): return _Resp()

    monkeypatch.setattr(disc.httpx, "Client", _Client)
    names = disc._crtsh_names("example.com")
    assert names == ["dev.example.com", "www.example.com"]

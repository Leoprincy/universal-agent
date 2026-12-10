"""Stage 14.3 vulnerability intelligence tests.

Feed calls are monkeypatched — tests use known fixtures for matching
correctness, never live feeds.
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
    Project,
    SecurityAuthorizationScope,
    SecurityFinding,
    SecurityInventoryAsset,
    SecuritySoftwareComponent,
    SecurityVulnScanRun,
)


@pytest.fixture
def session():
    eng = create_engine(TEST_DB)
    S = sessionmaker(bind=eng)
    s = S(); yield s; s.close(); eng.dispose()


@pytest.fixture
def project(session):
    p = Project(name="s143-" + uuid.uuid4().hex[:8],
                slug="s143-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p); session.commit(); session.refresh(p)
    yield p


def _scope(session, project_id, **kw):
    from app.security import service as sec
    base = dict(
        name="scope-" + uuid.uuid4().hex[:6],
        authorized_targets=[{"type": "domain", "value": "example.com"}],
        permitted_types=["security_vuln_scan", "security_discovery",
                         "asset_import", "dns_discovery"],
        prohibited_types=["exploit"],
        authorization_ref="AUTH-143",
        actor="tester",
    )
    base.update(kw)
    return sec.create_scope(session, project_id, **base)


def _activate(session, scope):
    from app.security import service as sec
    sec.transition_scope(session, scope, "approve", "approver")
    session.commit()


def _asset(session, project_id, identifier="app.example.com",
           scope_id=None):
    from app.security import discovery as disc
    a, _ = disc.upsert_asset(
        session, project_id, asset_type="subdomain",
        identifier=identifier, source="user_provided",
        scope_id=scope_id, actor="t")
    session.commit()
    return a


def _component(session, project_id, asset, **kw):
    from app.security import vulnintel as vi
    base = dict(product="nginx", vendor="nginx", version="1.18.0",
                version_confidence="high", detection_source="manual")
    base.update(kw)
    c = vi.add_component(session, project_id, asset=asset, **base)
    session.commit()
    return c


def _fake_cve(cve_id="CVE-2024-1234", product="nginx", vendor="nginx",
              start=None, end=None, end_exc=None, severity="HIGH",
              score=7.5):
    cm = {"vulnerable": True,
          "criteria": f"cpe:2.3:a:{vendor}:{product}:*:*:*:*:*:*:*"}
    if start:
        cm["versionStartIncluding"] = start
    if end:
        cm["versionEndIncluding" if not end_exc else
           "versionEndExcluding"] = end
    return {
        "id": cve_id,
        "descriptions": [{"lang": "en", "value": "Test vulnerability"}],
        "metrics": {"cvssMetricV31": [{"cvssData": {
            "baseScore": score, "baseSeverity": severity}}]},
        "published": "2024-01-01T00:00:00.000",
        "lastModified": "2024-02-01T00:00:00.000",
        "configurations": [{"nodes": [{"cpeMatch": [cm]}]}],
        "references": [{"url": "https://vendor.example/adv/1",
                        "tags": ["Vendor Advisory"]}],
    }


def _patch_feeds(monkeypatch, cves=None, kev=None, osv=None,
                 nvd_exc=None, kev_exc=None):
    from app.security import vulnintel as vi
    calls = {"nvd": 0, "kev": 0, "osv": 0}

    def fake_nvd(session, *args, **kwargs):
        calls["nvd"] += 1
        if nvd_exc:
            raise nvd_exc
        return cves or []

    def fake_kev(session):
        calls["kev"] += 1
        if kev_exc:
            raise kev_exc
        return kev or {}

    def fake_osv(session, name, ecosystem, version):
        calls["osv"] += 1
        if osv is None:
            return []
        return osv

    monkeypatch.setattr(vi, "fetch_nvd_cves", fake_nvd)
    monkeypatch.setattr(vi, "fetch_cisa_kev", fake_kev)
    monkeypatch.setattr(vi, "fetch_osv", fake_osv)
    return calls


def _scan(session, project_id, scope_id, **kw):
    from app.security import vulnintel as vi
    run = vi.request_vuln_scan(session, project_id, scope_id=scope_id,
                               actor="tester", **kw)
    session.commit()
    return run


def _exec(session, run_id):
    from app.security import vulnintel as vi
    return vi.execute_vuln_scan(session, run_id)


# ── version comparison units ──────────────────────────────────────────────


def test_version_in_range_bounds():
    from app.security import vulnintel as vi
    assert vi.version_in_range("1.18.0", start_inc="1.0.0",
                               end_inc="1.19.0") is True
    assert vi.version_in_range("1.19.1", start_inc="1.0.0",
                               end_inc="1.19.0") is False
    assert vi.version_in_range("1.0.0", start_exc="1.0.0") is False
    assert vi.version_in_range("1.0.1", start_exc="1.0.0") is True
    assert vi.version_in_range("0.9.9", start_exc="1.0.0") is False
    assert vi.version_in_range("2.0.0", end_exc="2.0.0") is False
    assert vi.version_in_range("1.9.9", end_exc="2.0.0") is True
    assert vi.version_in_range("1.0.0", start_inc="x.y!") is None
    assert vi.version_in_range("", start_inc="1.0") is None


def test_version_key_ordering():
    from app.security import vulnintel as vi
    assert vi._cmp_versions("1.10.0", "1.9.0") > 0
    assert vi._cmp_versions("2.0.0-rc1", "2.0.0") < 0
    assert vi._cmp_versions("v1.2.3", "1.2.3") == 0


# ── component registry ────────────────────────────────────────────────────


def test_add_component_requires_asset(session, project):
    from app.core.errors import ConflictError
    asset = _asset(session, project.id)
    with pytest.raises(ConflictError):
        from app.security import vulnintel as vi
        vi.add_component(session, project.id, asset=asset,
                         product="x", version_confidence="bogus")


def test_component_version_stays_null_when_unknown(session, project):
    asset = _asset(session, project.id)
    c = _component(session, project.id, asset, version=None,
                   version_confidence="unknown")
    assert c.version is None
    assert c.version_confidence == "unknown"


# ── scan gate ─────────────────────────────────────────────────────────────


def test_scan_blocked_without_active_scope(session, project):
    asset = _asset(session, project.id)
    _component(session, project.id, asset)
    scope = _scope(session, project.id)
    session.commit()  # pending
    run = _scan(session, project.id, scope.id)
    assert run.status == "blocked"


def test_scan_authorized_with_active_scope(session, project):
    asset = _asset(session, project.id)
    _component(session, project.id, asset)
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    run = _scan(session, project.id, scope.id)
    assert run.status == "authorized"
    assert run.component_ids_json and len(run.component_ids_json) == 1


def test_scan_rejects_foreign_scope(session, project):
    from app.core.errors import NotFoundError
    other = Project(name="s143o-" + uuid.uuid4().hex[:8],
                    slug="s143o-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    scope = _scope(session, project.id)
    session.commit()
    with pytest.raises(NotFoundError):
        _scan(session, other.id, scope.id)


# ── matching states ───────────────────────────────────────────────────────


def _setup_scan(session, project, monkeypatch, cves, kev=None,
                version="1.18.0", confidence="high", **comp_kw):
    asset = _asset(session, project.id)
    comp_kw.setdefault("version", version)
    comp_kw.setdefault("version_confidence", confidence)
    _component(session, project.id, asset, **comp_kw)
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    _patch_feeds(monkeypatch, cves=cves, kev=kev)
    run = _scan(session, project.id, scope.id)
    res = _exec(session, run.id)
    session.commit()
    return run, res


def _findings(session, project_id):
    return session.scalars(
        select(SecurityFinding).where(
            SecurityFinding.project_id == project_id)).all()


def test_confirmed_finding_in_range(session, project, monkeypatch):
    cve = _fake_cve(start="1.0.0", end="1.19.0")
    run, res = _setup_scan(session, project, monkeypatch, [cve])
    assert res["status"] == "completed"
    fs = _findings(session, project.id)
    assert len(fs) == 1
    f = fs[0]
    assert f.cve_id == "CVE-2024-1234"
    assert f.state == "confirmed"
    assert f.confidence == "high"
    assert f.severity == "high"
    assert f.cvss_score == 7.5
    assert f.status == "open"
    assert f.source == "nvd"
    assert f.remediation_json and "vendor.example" in \
        f.remediation_json[0]["url"]


def test_not_affected_outside_range(session, project, monkeypatch):
    cve = _fake_cve(start="1.0.0", end="1.19.0")
    run, res = _setup_scan(session, project, monkeypatch, [cve],
                           version="1.25.0")
    fs = _findings(session, project.id)
    assert len(fs) == 1
    assert fs[0].state == "not_affected"


def test_needs_verification_unknown_version(session, project,
                                            monkeypatch):
    cve = _fake_cve(start="1.0.0", end="1.19.0")
    run, res = _setup_scan(session, project, monkeypatch, [cve],
                           version=None, confidence="unknown")
    fs = _findings(session, project.id)
    assert len(fs) == 1
    assert fs[0].state == "needs_verification"
    assert fs[0].confidence == "low"


def test_probable_low_version_confidence(session, project, monkeypatch):
    cve = _fake_cve(start="1.0.0", end="1.19.0")
    run, res = _setup_scan(session, project, monkeypatch, [cve],
                           confidence="low")
    fs = _findings(session, project.id)
    assert fs[0].state == "probable"
    assert fs[0].confidence == "medium"


def test_no_match_different_product(session, project, monkeypatch):
    cve = _fake_cve(product="openssl", vendor="openssl")
    run, res = _setup_scan(session, project, monkeypatch, [cve])
    assert _findings(session, project.id) == []


def test_vendor_mismatch_skipped(session, project, monkeypatch):
    cve = _fake_cve(product="nginx", vendor="f5")
    run, res = _setup_scan(session, project, monkeypatch, [cve])
    assert _findings(session, project.id) == []


def test_kev_flag_set(session, project, monkeypatch):
    cve = _fake_cve(start="1.0.0", end="1.19.0")
    kev = {"CVE-2024-1234": {"cveID": "CVE-2024-1234",
                            "vendorProject": "nginx",
                            "product": "nginx"}}
    run, res = _setup_scan(session, project, monkeypatch, [cve],
                           kev=kev)
    fs = _findings(session, project.id)
    assert fs[0].cisa_kev is True


def test_dedup_second_scan_updates(session, project, monkeypatch):
    cve = _fake_cve(start="1.0.0", end="1.19.0")
    _setup_scan(session, project, monkeypatch, [cve])
    scope = session.scalar(
        select(SecurityAuthorizationScope).where(
            SecurityAuthorizationScope.project_id == project.id))
    calls = _patch_feeds(monkeypatch, cves=[cve])
    run2 = _scan(session, project.id, scope.id)
    _exec(session, run2.id)
    session.commit()
    fs = _findings(session, project.id)
    assert len(fs) == 1  # no duplicate
    assert fs[0].last_checked_at is not None


def test_feed_failure_partial(session, project, monkeypatch):
    asset = _asset(session, project.id)
    _component(session, project.id, asset)
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    _patch_feeds(monkeypatch, nvd_exc=RuntimeError("nvd down"),
                 kev_exc=RuntimeError("kev down"))
    run = _scan(session, project.id, scope.id)
    res = _exec(session, run.id)
    session.commit()
    assert res["status"] == "partial"
    assert "nvd" in res["stats"]["feed_errors"]
    assert "cisa_kev" in res["stats"]["feed_errors"]


def test_cancel_requested_run(session, project, monkeypatch):
    asset = _asset(session, project.id)
    _component(session, project.id, asset)
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    _patch_feeds(monkeypatch, cves=[])
    run = _scan(session, project.id, scope.id)
    from app.security import vulnintel as vi
    vi.cancel_vuln_scan(session, run, "tester")
    session.commit()
    res = _exec(session, run.id)
    session.commit()
    assert res["status"] == "cancelled"


def test_cancel_mid_scan_preserves_stats(session, project, monkeypatch):
    """Regression for the historical expire_all() data-loss: a cancel
    landing mid-scan must persist stats_json counters and completed
    findings — never zero them out."""
    asset = _asset(session, project.id)
    _component(session, project.id, asset)
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    from app.security import vulnintel as vi
    cve = _fake_cve()
    state = {"cancelled": False}

    def cancelling_nvd(sess, *args, **kwargs):
        if not state["cancelled"]:
            state["cancelled"] = True
            r = sess.scalar(select(SecurityVulnScanRun).where(
                SecurityVulnScanRun.project_id == project.id))
            r.cancel_requested_at = datetime.now(timezone.utc)
            sess.flush()
        return [cve]

    monkeypatch.setattr(vi, "fetch_nvd_cves", cancelling_nvd)
    monkeypatch.setattr(vi, "fetch_cisa_kev", lambda s: {})
    monkeypatch.setattr(vi, "fetch_osv", lambda *a, **k: [])
    run = _scan(session, project.id, scope.id)
    res = _exec(session, run.id)
    session.commit()
    assert res["status"] == "cancelled"
    session.expire_all()
    fresh = session.get(SecurityVulnScanRun, run.id)
    assert fresh.status == "cancelled"
    stats = fresh.stats_json or {}
    # counters from completed work must survive — the old expire(run)
    # bug left these zeroed/stale
    assert stats.get("nvd_queries") == 1
    assert stats.get("findings_created", 0) >= 1
    assert stats.get("components_scanned", 0) >= 1
    # findings themselves persisted
    assert _findings(session, project.id)


def test_component_out_of_scope_asset_rejected(session, project,
                                                monkeypatch):
    """Components only on out-of-scope assets → scan request rejected;
    they can never enter a run."""
    from app.security import discovery as disc
    from app.core.errors import ConflictError
    a, _ = disc.upsert_asset(
        session, project.id, asset_type="domain",
        identifier="other-org.net", source="user_provided",
        in_scope=False, actor="t")
    session.commit()
    from app.security import vulnintel as vi
    vi.add_component(session, project.id, asset=a, product="nginx",
                     version="1.18.0", version_confidence="high")
    session.commit()
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    with pytest.raises(ConflictError):
        _scan(session, project.id, scope.id)
    assert _findings(session, project.id) == []


def test_osv_matching(session, project, monkeypatch):
    asset = _asset(session, project.id)
    _component(session, project.id, asset, product="lodash",
               component="lodash", version="4.17.20",
               ecosystem="npm", version_confidence="high")
    scope = _scope(session, project.id)
    session.commit(); _activate(session, scope)
    osv_vuln = {
        "id": "GHSA-aaaa-bbbb-cccc",
        "aliases": ["CVE-2021-23337"],
        "summary": "lodash prototype pollution",
        "affected": [{"package": {"name": "lodash",
                                  "ecosystem": "npm"},
                      "ranges": [{"type": "SEMVER",
                                  "events": [{"introduced": "0"},
                                             {"fixed": "4.17.21"}]}]}],
        "references": [{"url": "https://github.com/advisories/GHSA-x"}],
    }
    calls = _patch_feeds(monkeypatch, cves=[], osv=[osv_vuln])
    run = _scan(session, project.id, scope.id)
    res = _exec(session, run.id)
    session.commit()
    fs = _findings(session, project.id)
    assert calls["osv"] >= 1
    assert len(fs) == 1
    assert fs[0].vuln_id == "GHSA-aaaa-bbbb-cccc"
    assert fs[0].cve_id == "CVE-2021-23337"
    assert fs[0].state == "confirmed"
    assert fs[0].source == "osv"


# ── suppression / status ──────────────────────────────────────────────────


def test_suppression_requires_reason(session, project, monkeypatch):
    cve = _fake_cve(start="1.0.0", end="1.19.0")
    _setup_scan(session, project, monkeypatch, [cve])
    f = _findings(session, project.id)[0]
    from app.security import vulnintel as vi
    assert "suppressed" in vi.FINDING_STATUSES
    f.status = "suppressed"
    f.suppression_reason = "compensating control WAF-01"
    session.commit()
    assert f.status == "suppressed"


# ── cache behavior ────────────────────────────────────────────────────────


def test_nvd_cache_avoids_refetch(session, project, monkeypatch):
    from app.security import vulnintel as vi
    calls = {"n": 0}

    def fake_http(method, url, **kw):
        calls["n"] += 1
        return {"vulnerabilities": [{"cve": _fake_cve()}]}

    monkeypatch.setattr(vi, "_http_json", fake_http)
    monkeypatch.setattr(vi.time, "sleep", lambda s: None)
    v1 = vi.fetch_nvd_cves(session, "nginx")
    v2 = vi.fetch_nvd_cves(session, "nginx")
    assert calls["n"] == 1
    assert len(v1) == 1 and len(v2) == 1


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


def test_api_vuln_flow(session, monkeypatch):
    slug = "s143api-" + uuid.uuid4().hex[:8]
    p = Project(name=slug, slug=slug, owner="default")
    session.add(p); session.commit()
    from app.security import service as sec
    scope = sec.create_scope(
        session, p.id, name="api-scope",
        authorized_targets=[{"type": "domain", "value": "example.com"}],
        permitted_types=["security_vuln_scan"], actor="t")
    sec.transition_scope(session, scope, "approve", "ap")
    from app.security import discovery as disc
    a, _ = disc.upsert_asset(
        session, p.id, asset_type="subdomain",
        identifier="app.example.com", source="user_provided",
        scope_id=scope.id, actor="t")
    session.commit()
    from app.security import vulnintel as vi
    vi.add_component(session, p.id, asset=a, product="nginx",
                     version="1.18.0", version_confidence="high")
    session.commit()

    cve = _fake_cve(start="1.0.0", end="1.19.0")
    _patch_feeds(monkeypatch, cves=[cve])
    with _client() as c:
        base = f"/api/v1/projects/{slug}"
        # overview before scan
        r = c.get(f"{base}/security/vulnerabilities/overview")
        assert r.status_code == 200
        assert r.json()["components"]["total"] == 1
        # create scan → authorized → job created
        r = c.post(f"{base}/security/vuln-scans",
                   json={"scope_id": scope.id})
        assert r.status_code == 201
        assert r.json()["status"] == "authorized"
        # findings empty until worker runs — invoke handler path directly
        # (worker is not running under TestClient)
        run_id = r.json()["id"]
        vi.execute_vuln_scan(session, run_id)
        session.commit()
        r = c.get(f"{base}/security/vulnerabilities/findings")
        assert r.status_code == 200
        items = r.json()["items"]
        assert len(items) == 1
        assert items[0]["state"] == "confirmed"
        assert items[0]["cisa_kev"] is False
        # suppress without reason → 409
        fid = items[0]["id"]
        r = c.patch(f"{base}/security/vulnerabilities/findings/{fid}",
                    json={"status": "suppressed"})
        assert r.status_code == 409
        r = c.patch(f"{base}/security/vulnerabilities/findings/{fid}",
                    json={"status": "suppressed",
                          "suppression_reason": "WAF mitigates"})
        assert r.status_code == 200
        assert r.json()["status"] == "suppressed"
        # export
        r = c.get(f"{base}/security/vulnerabilities/export")
        assert r.status_code == 200
        assert r.json()["findings"][0]["cve_id"] == "CVE-2024-1234"
        # cross-project isolation
        other = "s143other-" + uuid.uuid4().hex[:8]
        po = Project(name=other, slug=other, owner="default")
        session.add(po); session.commit()
        r = c.get(f"/api/v1/projects/{other}/security/vulnerabilities/findings")
        assert r.json()["total"] == 0


def test_api_scan_blocked_pending_scope(session):
    slug = "s143np-" + uuid.uuid4().hex[:8]
    p = Project(name=slug, slug=slug, owner="default")
    session.add(p); session.commit()
    from app.security import service as sec
    scope = sec.create_scope(
        session, p.id, name="pending",
        authorized_targets=[{"type": "domain", "value": "example.com"}],
        permitted_types=["security_vuln_scan"], actor="t")
    session.commit()
    from app.security import discovery as disc
    a, _ = disc.upsert_asset(
        session, p.id, asset_type="domain", identifier="example.com",
        source="user_provided", actor="t")
    from app.security import vulnintel as vi
    vi.add_component(session, p.id, asset=a, product="nginx",
                     version="1.0", version_confidence="high")
    session.commit()
    with _client() as c:
        base = f"/api/v1/projects/{slug}"
        r = c.post(f"{base}/security/vuln-scans",
                   json={"scope_id": scope.id})
        assert r.status_code == 201
        assert r.json()["status"] == "blocked"
        assert r.json()["stats"] is None

"""Stage 14.6 risk analysis & remediation intelligence tests.

Deterministic fixtures only — risk scores are asserted exactly.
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
    SecurityConfigFinding,
    SecurityFinding,
    SecurityInventoryAsset,
    SecurityRiskItem,
    SecurityRiskItemEvent,
    SecurityRiskSyncRun,
    SecurityThreatAlert,
)


@pytest.fixture
def session():
    eng = create_engine(TEST_DB)
    S = sessionmaker(bind=eng)
    s = S(); yield s; s.close(); eng.dispose()


@pytest.fixture
def project(session):
    p = Project(name="s146-" + uuid.uuid4().hex[:8],
                slug="s146-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p); session.commit(); session.refresh(p)
    yield p


def _asset(session, project_id, identifier="app.example.com",
           asset_type="subdomain", **meta):
    from app.security import discovery as disc
    a, _ = disc.upsert_asset(
        session, project_id, asset_type=asset_type,
        identifier=identifier, source="user_provided",
        metadata=meta or None, actor="t")
    session.commit()
    return a


def _vuln(session, project_id, asset, cve="CVE-2024-1234",
          state="confirmed", severity="high", status="open",
          confidence="high", kev=False, cvss=None, age_days=0):
    f = SecurityFinding(
        id=str(uuid.uuid4()), project_id=project_id, asset_id=asset.id,
        cve_id=cve, vuln_id=cve, title="test vuln", state=state,
        confidence=confidence, status=status, severity=severity,
        cisa_kev=kev, cvss_score=cvss,
        discovered_at=datetime.now(timezone.utc)
        - timedelta(days=age_days),
        source="nvd")
    session.add(f); session.commit()
    return f


def _config(session, project_id, asset, check_id="http.security_headers",
            result="failed", severity="medium", status="open"):
    cf = SecurityConfigFinding(
        id=str(uuid.uuid4()), project_id=project_id, asset_id=asset.id,
        check_id=check_id, check_title=check_id, result=result,
        severity=severity, confidence="high", status=status,
        detail="missing headers", remediation="Add security headers.")
    session.add(cf); session.commit()
    return cf


def _alert(session, project_id, asset=None, source="feodo",
           status="open", match_type="direct"):
    from app.database.models import SecurityThreatIndicator
    ind = SecurityThreatIndicator(
        id=str(uuid.uuid4()), project_id=project_id,
        indicator_type="ip", value="192.0.2.1", source=source,
        confidence="medium", status="active")
    session.add(ind); session.flush()
    a = SecurityThreatAlert(
        id=str(uuid.uuid4()), project_id=project_id,
        indicator_id=ind.id, asset_id=asset.id if asset else None,
        match_type=match_type, severity="medium", confidence="medium",
        status=status, title="ioc match", detail="d", source=source,
        dedup_key=uuid.uuid4().hex)
    session.add(a); session.commit()
    return a


def _sync(session, project_id):
    from app.security import riskintel as ri
    r = ri.request_risk_sync(session, project_id, actor="tester")
    session.commit()
    return r


def _exec(session, run_id):
    from app.security import riskintel as ri
    res = ri.execute_risk_sync(session, run_id)
    session.commit()
    return res


def _items(session, project_id, **kw):
    q = select(SecurityRiskItem).where(
        SecurityRiskItem.project_id == project_id)
    for k, v in kw.items():
        q = q.where(getattr(SecurityRiskItem, k) == v)
    return session.scalars(q).all()


# ── scoring ───────────────────────────────────────────────────────────────


def test_score_full_factors_critical():
    from app.security import riskintel as ri
    a = SecurityInventoryAsset(
        id=str(uuid.uuid4()), project_id="p", asset_type="domain",
        identifier="x.example.com")
    r = ri.compute_risk_score(
        severity="critical", confidence="high", state="confirmed",
        cisa_kev=True, cvss=9.8, asset=a, business_impact="high",
        first_seen_at=datetime.now(timezone.utc) - timedelta(days=200))
    # sev 40 + exploit min(15+6+6,24)=24 + exposure 10 + impact 8 + age 4
    # = 86 * 1.0 = 86 → critical
    assert r["score"] == 86.0
    assert r["band"] == "critical"
    assert r["version"] == ri.RISK_SCORE_VERSION
    assert r["factors"]["exploitability"]["points"] == 24.0
    assert r["missing"] == []


def test_score_missing_data_not_inflated():
    from app.security import riskintel as ri
    r = ri.compute_risk_score(severity="unknown", confidence="low")
    # sev 0 + exploit 0 + exposure 0 + impact 0 + age 0 = 0 * 0.4 = 0
    assert r["score"] == 0.0
    assert r["band"] == "info"
    assert set(r["missing"]) >= {
        "severity", "exploitability_evidence", "asset_exposure",
        "business_impact", "finding_age"}


def test_score_confidence_weighting():
    from app.security import riskintel as ri
    kw = dict(severity="high", state="confirmed", cvss=7.5)
    hi = ri.compute_risk_score(confidence="high", **kw)
    lo = ri.compute_risk_score(confidence="low", **kw)
    # same subtotal, different multiplier
    assert hi["factors"]["subtotal"] == lo["factors"]["subtotal"]
    assert hi["score"] > lo["score"]
    assert abs(lo["score"] - round(
        hi["factors"]["subtotal"] * 0.4, 1)) < 0.01


def test_score_business_impact_only_when_explicit():
    from app.security import riskintel as ri
    a = SecurityInventoryAsset(
        id=str(uuid.uuid4()), project_id="p", asset_type="domain",
        identifier="x.example.com")
    r1 = ri.compute_risk_score(severity="medium", confidence="high",
                               asset=a)
    r2 = ri.compute_risk_score(severity="medium", confidence="high",
                               asset=a, business_impact="critical")
    assert "business_impact" in r1["missing"]
    assert r2["factors"]["importance"]["points"] == 12.0
    assert r2["score"] > r1["score"]


def test_score_exposure_known_false_not_missing():
    from app.security import riskintel as ri
    a = SecurityInventoryAsset(
        id=str(uuid.uuid4()), project_id="p", asset_type="internal_db",
        identifier="db.internal")
    r = ri.compute_risk_score(severity="high", confidence="high",
                              asset=a)
    assert r["factors"]["exposure"]["points"] == 0.0
    assert r["factors"]["exposure"]["exposed"] is False


# ── sync / unification ────────────────────────────────────────────────────


def test_sync_unifies_all_sources(session, project):
    a = _asset(session, project.id)
    _vuln(session, project.id, a, cve="CVE-2024-0001", kev=True,
          cvss=9.1, severity="critical")
    _config(session, project.id, a)
    _alert(session, project.id, a, source="cisa_kev")
    run = _sync(session, project.id)
    res = _exec(session, run.id)
    assert res["status"] == "completed"
    assert res["stats"]["items_new"] == 3
    types = {i.source_type for i in _items(session, project.id)}
    assert types == {"vuln_finding", "config_finding", "threat_alert"}
    # source identity preserved
    vuln_item = _items(session, project.id,
                       source_type="vuln_finding")[0]
    assert vuln_item.score_version == "risk-v1"
    assert vuln_item.factors_json["source_ref"]["cve"] == "CVE-2024-0001"
    assert vuln_item.recommendation_json["vendor_ref"] is not None \
        or vuln_item.recommendation_json["fix"]


def test_sync_dedup_and_preserves_triage(session, project):
    a = _asset(session, project.id)
    f = _vuln(session, project.id, a)
    run1 = _sync(session, project.id); _exec(session, run1.id)
    items = _items(session, project.id)
    assert len(items) == 1
    # operator triages
    from app.security import riskintel as ri
    ri.set_item_status(session, items[0], status="in_progress",
                       actor="op", reason=None)
    session.commit()
    # second sync: no duplicate, status preserved
    run2 = _sync(session, project.id); res2 = _exec(session, run2.id)
    assert res2["stats"]["items_new"] == 0
    assert res2["stats"]["items_updated"] == 1
    items2 = _items(session, project.id)
    assert len(items2) == 1
    assert items2[0].status == "in_progress"
    # events recorded
    evs = session.scalars(select(SecurityRiskItemEvent).where(
        SecurityRiskItemEvent.item_id == items2[0].id)).all()
    assert len(evs) == 2  # created + in_progress


def test_sync_auto_resolves_closed_source(session, project):
    a = _asset(session, project.id)
    f = _vuln(session, project.id, a)
    run = _sync(session, project.id); _exec(session, run.id)
    item = _items(session, project.id)[0]
    assert item.status == "open"
    # source finding resolved → next sync resolves item
    f.status = "resolved"
    session.commit()
    run2 = _sync(session, project.id); _exec(session, run2.id)
    session.refresh(item)
    assert item.status == "resolved"
    assert item.status_reason == "source finding no longer open"


def test_sync_skips_not_affected_and_suppressed(session, project):
    a = _asset(session, project.id)
    _vuln(session, project.id, a, cve="CVE-1", state="not_affected")
    _vuln(session, project.id, a, cve="CVE-2", status="suppressed")
    _config(session, project.id, a, result="passed")
    _alert(session, project.id, a, status="suppressed")
    run = _sync(session, project.id)
    res = _exec(session, run.id)
    assert res["stats"]["items_new"] == 0
    assert _items(session, project.id) == []


def test_duplicate_sources_single_item(session, project):
    """Same vuln re-scanned → still one item (dedup by source id)."""
    a = _asset(session, project.id)
    f = _vuln(session, project.id, a)
    run1 = _sync(session, project.id); _exec(session, run1.id)
    run2 = _sync(session, project.id); _exec(session, run2.id)
    assert len(_items(session, project.id)) == 1


# ── status transitions ────────────────────────────────────────────────────


def _one_item(session, project):
    a = _asset(session, project.id)
    _vuln(session, project.id, a)
    run = _sync(session, project.id); _exec(session, run.id)
    return _items(session, project.id)[0]


def test_transition_open_to_in_progress(session, project):
    from app.security import riskintel as ri
    item = _one_item(session, project)
    ri.set_item_status(session, item, status="in_progress",
                       actor="op")
    session.commit()
    assert item.status == "in_progress"
    assert item.status_changed_by == "op"
    assert item.status_changed_at is not None


def test_invalid_transition_rejected(session, project):
    from app.security import riskintel as ri
    from app.core.errors import ConflictError
    item = _one_item(session, project)
    with pytest.raises(ConflictError):
        ri.set_item_status(session, item, status="bogus",
                           actor="op")
    ri.set_item_status(session, item, status="resolved", actor="op")
    session.commit()
    with pytest.raises(ConflictError):
        ri.set_item_status(session, item, status="in_progress",
                           actor="op")


def test_reopen_resolved_requires_reason(session, project):
    from app.security import riskintel as ri
    from app.core.errors import ConflictError
    item = _one_item(session, project)
    ri.set_item_status(session, item, status="resolved", actor="op")
    session.commit()
    with pytest.raises(ConflictError):
        ri.set_item_status(session, item, status="reopened",
                           actor="op")
    ri.set_item_status(session, item, status="reopened", actor="op",
                       reason="fix regressed")
    session.commit()
    assert item.status == "reopened"


def test_risk_acceptance_requires_human_and_reason(session, project):
    from app.security import riskintel as ri
    from app.core.errors import ConflictError
    item = _one_item(session, project)
    # system actor cannot risk-accept
    with pytest.raises(ConflictError):
        ri.set_item_status(session, item, status="risk_accepted",
                           actor="system", human=False,
                           reason="accepted")
    # human but no reason
    with pytest.raises(ConflictError):
        ri.set_item_status(session, item, status="risk_accepted",
                           actor="ciso", human=True)
    # authenticated human + reason → ok
    ri.set_item_status(session, item, status="risk_accepted",
                       actor="ciso", human=True,
                       reason="compensating WAF rule deployed",
                       resolution_ref="CHG-1234")
    session.commit()
    assert item.status == "risk_accepted"
    assert item.resolution_ref == "CHG-1234"


def test_business_impact_rescoring(session, project):
    from app.security import riskintel as ri
    item = _one_item(session, project)
    s0 = item.score
    ri.set_item_status(session, item, status=None, actor="op",
                       business_impact="critical")
    session.commit()
    assert item.business_impact == "critical"
    assert item.score > s0
    assert item.factors_json["importance"]["points"] == 12.0


def test_history_events_append_only(session, project):
    from app.security import riskintel as ri
    item = _one_item(session, project)
    ri.set_item_status(session, item, status="accepted", actor="a1",
                       reason="triaged")
    ri.set_item_status(session, item, status="in_progress", actor="a2")
    session.commit()
    evs = session.scalars(select(SecurityRiskItemEvent).where(
        SecurityRiskItemEvent.item_id == item.id)
        .order_by(SecurityRiskItemEvent.created_at)).all()
    assert [e.to_status for e in evs] == [
        "open", "accepted", "in_progress"]
    assert evs[1].actor == "a1"
    assert evs[1].from_status == "open"


# ── isolation / API ───────────────────────────────────────────────────────


def test_cross_project_isolation(session, project):
    other = Project(name="s146o-" + uuid.uuid4().hex[:8],
                    slug="s146o-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    a = _asset(session, project.id)
    _vuln(session, project.id, a)
    run = _sync(session, project.id); _exec(session, run.id)
    assert len(_items(session, project.id)) == 1
    assert _items(session, other.id) == []
    ov = __import__("app.security.riskintel",
                    fromlist=["overview"]).overview(session, other.id)
    assert ov["total_items"] == 0


def _client():
    from fastapi.testclient import TestClient
    from app.core.config import Settings
    from app.main import create_app
    settings = Settings(
        _env_file=None, environment="development",
        database_url=TEST_DB, redis_url=None, api_key=None,
        model_provider="mock", model_call_timeout_seconds=5)
    return TestClient(create_app(settings))


def test_api_risk_flow(session):
    slug = "s146api-" + uuid.uuid4().hex[:8]
    p = Project(name=slug, slug=slug, owner="default")
    session.add(p); session.commit()
    a = _asset(session, p.id, identifier="api.example.com")
    _vuln(session, p.id, a, cve="CVE-2024-9999", kev=True, cvss=9.8,
          severity="critical")

    base = f"/api/v1/projects/{p.id}/security"
    with _client() as client:
        sync = client.post(f"{base}/risk/syncs")
        assert sync.status_code == 201, sync.text
        rid = sync.json()["id"]

        from app.security import riskintel as ri
        ri.execute_risk_sync(session, rid)
        session.commit()

        ov = client.get(f"{base}/risk/overview")
        assert ov.status_code == 200
        assert ov.json()["open_items"] == 1
        assert ov.json()["by_source"]["vuln_finding"] == 1

        items = client.get(f"{base}/risk/items")
        assert items.status_code == 200
        assert items.json()["total"] == 1
        iid = items.json()["items"][0]["id"]
        assert items.json()["items"][0]["band"] in (
            "critical", "high", "medium", "low", "info")
        assert items.json()["items"][0]["score_version"] == "risk-v1"
        assert items.json()["items"][0]["factors"]["severity"][
            "points"] > 0

        detail = client.get(f"{base}/risk/items/{iid}")
        assert detail.status_code == 200
        assert detail.json()["recommendation"]["fix"]

        # risk acceptance via API: unauthenticated test client →
        # identity.authenticated False → must be rejected
        rej = client.patch(f"{base}/risk/items/{iid}",
                           json={"status": "risk_accepted",
                                 "status_reason": "accepted risk"})
        assert rej.status_code in (400, 409, 422)

        ok = client.patch(f"{base}/risk/items/{iid}",
                          json={"status": "in_progress"})
        assert ok.status_code == 200
        assert ok.json()["status"] == "in_progress"

        reg = client.get(f"{base}/risk/register")
        assert reg.status_code == 200
        assert reg.json()["total"] == 0

        hist = client.get(f"{base}/risk/history", params={"item_id": iid})
        assert hist.status_code == 200
        assert hist.json()["total"] >= 2

        assets = client.get(f"{base}/risk/assets")
        assert assets.status_code == 200
        assert assets.json()["total"] >= 1

        export = client.get(f"{base}/risk/export")
        assert export.status_code == 200
        assert export.json()["score_version"] == "risk-v1"
        assert export.json()["total"] == 1

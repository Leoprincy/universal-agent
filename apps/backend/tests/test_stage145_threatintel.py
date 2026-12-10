"""Stage 14.5 threat & attack-surface intelligence tests.

All feed access is monkeypatched — parsers run against controlled
fixtures, never live feeds.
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
    SecurityAssetRelationship,
    SecurityFinding,
    SecurityInventoryAsset,
    SecurityThreatAlert,
    SecurityThreatIndicator,
    SecurityThreatSyncRun,
)


@pytest.fixture
def session():
    eng = create_engine(TEST_DB)
    S = sessionmaker(bind=eng)
    s = S(); yield s; s.close(); eng.dispose()


@pytest.fixture
def project(session):
    p = Project(name="s145-" + uuid.uuid4().hex[:8],
                slug="s145-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p); session.commit(); session.refresh(p)
    yield p


def _asset(session, project_id, identifier="app.example.com",
           asset_type="subdomain", scope_id=None):
    from app.security import discovery as disc
    a, _ = disc.upsert_asset(
        session, project_id, asset_type=asset_type,
        identifier=identifier, source="user_provided",
        scope_id=scope_id, actor="t")
    session.commit()
    return a


def _finding(session, project_id, asset, cve="CVE-2024-1234",
             state="confirmed", severity="high", status="open"):
    f = SecurityFinding(
        id=str(uuid.uuid4()), project_id=project_id, asset_id=asset.id,
        cve_id=cve, vuln_id=cve, title="test vuln", state=state,
        confidence="high", status=status, severity=severity,
        source="nvd")
    session.add(f); session.commit()
    return f


def _run(session, project_id, feeds=None):
    from app.security import threatintel as ti
    r = ti.request_threat_sync(session, project_id, feeds=feeds,
                               actor="tester")
    session.commit()
    return r


def _exec(session, run_id):
    from app.security import threatintel as ti
    res = ti.execute_threat_sync(session, run_id)
    session.commit()
    return res


def _indicators(session, project_id, **kw):
    q = select(SecurityThreatIndicator).where(
        SecurityThreatIndicator.project_id == project_id)
    for k, v in kw.items():
        q = q.where(getattr(SecurityThreatIndicator, k) == v)
    return session.scalars(q).all()


def _alerts(session, project_id, **kw):
    q = select(SecurityThreatAlert).where(
        SecurityThreatAlert.project_id == project_id)
    for k, v in kw.items():
        q = q.where(getattr(SecurityThreatAlert, k) == v)
    return session.scalars(q).all()


def _fake_feeds(monkeypatch, per_feed=None, fail=None):
    """Replace every feed parser with fixtures. per_feed maps
    feed_id → list of indicator dicts; fail maps feed_id → exc."""
    from app.security import threatintel as ti
    per_feed = per_feed or {}
    fail = fail or {}
    for fid, feed in ti.FEEDS.items():
        def make(fid=fid):
            def parser(session, body):
                if fid in fail:
                    raise fail[fid]
                return per_feed.get(fid, []), {"fixture": True}
            return parser
        monkeypatch.setattr(feed, "parser", make())


# ── normalization ─────────────────────────────────────────────────────────


def test_normalize_ip_canonical():
    from app.security import threatintel as ti
    assert ti.normalize_indicator("ip", "  93.184.216.34 ") == \
        "93.184.216.34"
    assert ti.normalize_indicator("ip", "::1") == "::1"
    assert ti.normalize_indicator("ip", "999.1.1.1") is None
    assert ti.normalize_indicator("ip", "not-an-ip") is None


def test_normalize_domain_url():
    from app.security import threatintel as ti
    assert ti.normalize_indicator("domain", "EVIL.Example.COM.") == \
        "evil.example.com"
    assert ti.normalize_indicator(
        "url", "HTTP://Bad.example.com:8080/x/") == \
        "bad.example.com:8080/x"
    assert ti.normalize_indicator("domain", "") is None
    assert ti.normalize_indicator("url", "ht!tp://") is None


def test_normalize_hash_cve():
    from app.security import threatintel as ti
    assert ti.normalize_indicator("hash", "A" * 40) == "a" * 40
    assert ti.normalize_indicator("hash", "zz" * 20) is None
    assert ti.normalize_indicator("cve", "cve-2024-1234") == \
        "CVE-2024-1234"
    assert ti.normalize_indicator("cve", "CVE-2024") is None
    assert ti.normalize_indicator("bogus", "x") is None


def test_untrusted_value_sanitized():
    from app.security import threatintel as ti
    # control characters stripped, never executed/stored raw
    v = ti.normalize_indicator("other", "bad\x00\x07value\n")
    assert v == "badvalue"
    assert "\x00" not in (v or "")
    # oversized values bounded
    assert len(ti.normalize_indicator("other", "x" * 5000) or "") <= 200


# ── feed parsers ──────────────────────────────────────────────────────────


def test_parse_urlhaus_fixture(session, monkeypatch):
    from app.security import threatintel as ti
    monkeypatch.setattr(ti, "_urlhaus_key", lambda: "test-key")
    body = {"query_status": "ok", "urls": [
        {"id": "1", "url": "http://evil.example/payload.exe",
         "url_status": "online", "threat": "malware_download",
         "tags": ["exe"], "dateadded": "2026-11-01 10:00:00",
         "reporter": "abuse.ch"},
        {"id": "2", "url": "https://bad.test/x", "url_status": "offline",
         "threat": "phishing", "tags": [],
         "dateadded": "2026-11-02 10:00:00"},
    ]}
    monkeypatch.setattr(ti, "_urlhaus_key", lambda: "test-key")
    monkeypatch.setattr(ti, "_http_get_json",
                        lambda url, headers=None: body)
    # bypass raw cache
    monkeypatch.setattr(ti, "_cache_get", lambda *a, **k: None)
    monkeypatch.setattr(ti, "_cache_put", lambda *a, **k: None)
    inds, meta = ti._parse_urlhaus(session, "")
    assert meta["entries"] == 2
    assert inds[0]["type"] == "url"
    assert inds[0]["confidence"] == "medium"
    assert inds[0]["context"]["threat"] == "malware_download"
    assert inds[0]["published_at"] is not None


def test_parse_urlhaus_malformed_raises(session, monkeypatch):
    from app.security import threatintel as ti
    monkeypatch.setattr(ti, "_urlhaus_key", lambda: "test-key")
    monkeypatch.setattr(ti, "_http_get_json",
                        lambda url, headers=None: {"query_status": "ok"})
    monkeypatch.setattr(ti, "_cache_get", lambda *a, **k: None)
    monkeypatch.setattr(ti, "_cache_put", lambda *a, **k: None)
    with pytest.raises(ValueError):
        ti._parse_urlhaus(session, "")


def test_parse_urlhaus_skipped_without_key(session, monkeypatch):
    from app.security import threatintel as ti
    monkeypatch.setattr(ti, "_urlhaus_key", lambda: None)
    with pytest.raises(ti.FeedSkipped):
        ti._parse_urlhaus(session, "")


def test_parse_feodo_fixture(session, monkeypatch):
    from app.security import threatintel as ti
    csv_text = ("# Feodo Tracker Blocklist\n"
                "5.9.8.7:443\n1.2.3.4:8080\n# comment\n9.9.9.9\n")
    monkeypatch.setattr(ti, "_http_get_text", lambda url: csv_text)
    monkeypatch.setattr(ti, "_cache_get", lambda *a, **k: None)
    monkeypatch.setattr(ti, "_cache_put", lambda *a, **k: None)
    inds, meta = ti._parse_feodo(session, "")
    assert meta["entries"] == 3
    vals = {i["value"] for i in inds}
    assert vals == {"5.9.8.7", "1.2.3.4", "9.9.9.9"}
    ports = {i["context"]["port"] for i in inds if i["context"]}
    assert "443" in ports and "8080" in ports


def test_parse_feodo_header_format(session, monkeypatch):
    """Current upstream format: header row + dst_ip/dst_port/malware/
    c2_status/first_seen_utc columns, plus malformed rows."""
    from app.security import threatintel as ti
    csv_text = (
        "first_seen_utc,dst_ip,dst_port,malware,c2_status,\n"
        "2026-01-01 10:00:00,185.220.101.1,443,TrickBot,offline,\n"
        "2026-01-02 11:00:00,45.155.204.2,8080,Qakbot,online,\n"
        "malformed-row-without-ip,\n"
        "2026-01-03 12:00:00,,,NoMalware,online,\n"
        "# trailing comment\n")
    monkeypatch.setattr(ti, "_http_get_text", lambda url: csv_text)
    monkeypatch.setattr(ti, "_cache_get", lambda *a, **k: None)
    monkeypatch.setattr(ti, "_cache_put", lambda *a, **k: None)
    inds, meta = ti._parse_feodo(session, "")
    assert meta["entries"] == 2
    assert meta["skipped"] >= 1
    by_ip = {i["value"]: i for i in inds}
    assert set(by_ip) == {"185.220.101.1", "45.155.204.2"}
    i1 = by_ip["185.220.101.1"]
    assert i1["context"]["malware"] == "TrickBot"
    assert i1["context"]["c2_status"] == "offline"
    assert i1["context"]["port"] == "443"
    assert i1["published_at"] == "2026-01-01 10:00:00"


def test_parse_et_compromised_fixture(session, monkeypatch):
    from app.security import threatintel as ti
    text = ("# ET Compromised IPs\n1.2.3.4\n5.6.7.8\n\n# tail\n9.9.9.9\n")
    monkeypatch.setattr(ti, "_http_get_text", lambda url, **k: text)
    monkeypatch.setattr(ti, "_cache_get", lambda *a, **k: None)
    monkeypatch.setattr(ti, "_cache_put", lambda *a, **k: None)
    inds, meta = ti._parse_et_compromised(session, "")
    assert meta["entries"] == 3
    assert {i["value"] for i in inds} == {"1.2.3.4", "5.6.7.8", "9.9.9.9"}
    assert all(i["type"] == "ip" for i in inds)


def test_parse_kev_fixture(session, monkeypatch):
    from app.security import threatintel as ti
    monkeypatch.setattr(
        ti.vulnintel, "fetch_cisa_kev", lambda s: {
            "CVE-2024-9999": {
                "cveID": "CVE-2024-9999",
                "vendorProject": "Acme", "product": "Widget",
                "dateAdded": "2026-01-01",
                "knownRansomwareCampaignUse": "Known",
                "dueDate": "2026-02-01"}})
    inds, meta = ti._parse_cisa_kev(session, "")
    assert meta["entries"] == 1
    assert inds[0]["type"] == "cve" and inds[0]["value"] == "CVE-2024-9999"
    assert inds[0]["confidence"] == "high"
    assert inds[0]["context"]["product"] == "Widget"


# ── sync orchestration ────────────────────────────────────────────────────


def test_sync_ingests_and_dedups(session, project, monkeypatch):
    _fake_feeds(monkeypatch, per_feed={
        "feodo": [{"type": "ip", "value": "5.6.7.8",
                   "confidence": "medium", "context": {"port": "443"}}],
        "urlhaus": [{"type": "url",
                     "value": "http://evil.example/x",
                     "confidence": "medium"}],
        "cisa_kev": [{"type": "cve", "value": "CVE-2024-0001",
                      "confidence": "high"}],
    })
    run = _run(session, project.id)
    assert run.status == "requested"
    res = _exec(session, run.id)
    assert res["status"] == "completed"
    assert res["stats"]["indicators_new"] == 3
    assert res["stats"]["feeds_ok"] == 4   # incl. et_compromised

    # second sync — same indicators refresh, never duplicate
    run2 = _run(session, project.id)
    res2 = _exec(session, run2.id)
    assert res2["status"] == "completed"
    assert res2["stats"]["indicators_new"] == 0
    assert res2["stats"]["indicators_updated"] == 3
    assert len(_indicators(session, project.id)) == 3


def test_feed_failure_degrades_to_partial(session, project, monkeypatch):
    _fake_feeds(monkeypatch,
                per_feed={"feodo": [{"type": "ip", "value": "1.1.1.1"}]},
                fail={"urlhaus": ConnectionError("feed down")})
    run = _run(session, project.id)
    res = _exec(session, run.id)
    assert res["status"] == "partial"
    assert "urlhaus" in res["stats"]["feed_errors"]
    # other feeds still ingested (kev, feodo, et)
    assert res["stats"]["feeds_ok"] == 3
    assert len(_indicators(session, project.id)) >= 1


def test_skipped_feed_not_a_failure(session, project, monkeypatch):
    from app.security import threatintel as ti
    _fake_feeds(monkeypatch, per_feed={
        "feodo": [{"type": "ip", "value": "3.3.3.3"}]})
    # make urlhaus skip like a missing API key would
    feed = ti.FEEDS["urlhaus"]
    def skip(session, body):
        raise ti.FeedSkipped("requires key")
    monkeypatch.setattr(feed, "parser", skip)
    run = _run(session, project.id)
    res = _exec(session, run.id)
    assert res["status"] == "completed"      # skip ≠ failure
    assert "urlhaus" in res["stats"]["feeds_skipped"]
    assert "urlhaus" not in res["stats"]["feed_errors"]


def test_all_feeds_down_fails(session, project, monkeypatch):
    _fake_feeds(monkeypatch, fail={
        fid: RuntimeError("down") for fid in
        ("cisa_kev", "urlhaus", "feodo", "et_compromised")})
    run = _run(session, project.id)
    res = _exec(session, run.id)
    assert res["status"] == "partial"   # all failed but honest stats
    assert res["stats"]["feeds_failed"] == 4


def test_unknown_feed_rejected(session, project):
    with pytest.raises(Exception) as ei:
        _run(session, project.id, feeds=["bogus_feed"])
    assert getattr(ei.value, "code", "") == "unknown_feed"


def test_unparseable_indicators_dropped(session, project, monkeypatch):
    _fake_feeds(monkeypatch, per_feed={
        "feodo": [{"type": "ip", "value": "999.999.1.1"},   # invalid
                  {"type": "ip", "value": "8.8.8.8"},
                  {"type": "cve", "value": "not-a-cve"}]})
    run = _run(session, project.id)
    res = _exec(session, run.id)
    assert res["stats"]["parse_dropped"] == 2
    assert len(_indicators(session, project.id)) == 1


def test_indicator_expiry_marks_and_resolves_alerts(session, project,
                                                     monkeypatch):
    from app.security import threatintel as ti
    _fake_feeds(monkeypatch, per_feed={
        "feodo": [{"type": "ip", "value": "5.5.5.5",
                   "confidence": "medium"}]})
    a = _asset(session, project.id, identifier="5.5.5.5",
               asset_type="ip")
    run = _run(session, project.id, feeds=["feodo"])
    _exec(session, run.id)
    alerts = _alerts(session, project.id)
    assert len(alerts) == 1 and alerts[0].status == "open"

    # force the indicator stale → next sync expires it + resolves alert
    ind = _indicators(session, project.id)[0]
    ind.last_seen_at = datetime.now(timezone.utc) - timedelta(days=30)
    session.commit()
    run2 = _run(session, project.id, feeds=["feodo"])
    # feed returns same IP again → re-observed, stays active; instead
    # simulate feed no longer reporting it:
    _fake_feeds(monkeypatch, per_feed={"feodo": []})
    res = _exec(session, run2.id)
    session.refresh(ind)
    assert ind.status == "expired"
    session.refresh(alerts[0])
    assert alerts[0].status == "resolved"


def test_kill_switch_blocks_sync(session, project):
    proj = session.get(Project, project.id)
    proj.metadata_json = {**(proj.metadata_json or {}),
                          "security_disabled": True}
    session.commit()
    run = _run(session, project.id)
    assert run.status == "blocked"
    res = _exec(session, run.id)
    assert res["status"] == "blocked"
    proj.metadata_json = {**(proj.metadata_json or {}),
                          "security_disabled": False}
    session.commit()


def test_cancel_sync(session, project, monkeypatch):
    _fake_feeds(monkeypatch)
    run = _run(session, project.id)
    run.cancel_requested_at = datetime.now(timezone.utc)
    session.commit()
    res = _exec(session, run.id)
    assert res["status"] == "cancelled"


def test_sync_audit_events(session, project, monkeypatch):
    from app.database.models import SecurityAuditEvent
    _fake_feeds(monkeypatch, per_feed={
        "feodo": [{"type": "ip", "value": "2.2.2.2"}]})
    run = _run(session, project.id, feeds=["feodo"])
    _exec(session, run.id)
    evs = session.scalars(
        select(SecurityAuditEvent).where(
            SecurityAuditEvent.project_id == project.id,
            SecurityAuditEvent.event_type.like("threat_sync_%"))
    ).all()
    types = {e.event_type for e in evs}
    assert "threat_sync_requested" in types
    assert "threat_sync_completed" in types


# ── correlation ───────────────────────────────────────────────────────────


def test_direct_ip_match(session, project, monkeypatch):
    _fake_feeds(monkeypatch, per_feed={
        "feodo": [{"type": "ip", "value": "93.184.216.34",
                   "confidence": "medium"}]})
    a = _asset(session, project.id, identifier="93.184.216.34",
               asset_type="ip")
    run = _run(session, project.id, feeds=["feodo"])
    _exec(session, run.id)
    alerts = _alerts(session, project.id)
    assert len(alerts) == 1
    al = alerts[0]
    assert al.match_type == "direct"
    assert al.asset_id == a.id
    assert al.status == "open"
    assert "not evidence of compromise" in (al.detail or "")


def test_direct_domain_and_url_host(session, project, monkeypatch):
    _fake_feeds(monkeypatch, per_feed={
        "urlhaus": [{"type": "url",
                     "value": "http://app.example.com/payload",
                     "confidence": "medium"}]})
    a = _asset(session, project.id, identifier="app.example.com",
               asset_type="subdomain")
    run = _run(session, project.id, feeds=["urlhaus"])
    _exec(session, run.id)
    alerts = _alerts(session, project.id)
    assert len(alerts) == 1
    assert alerts[0].match_type == "contextual"  # url→host relation
    assert alerts[0].asset_id == a.id


def test_direct_cve_matches_finding(session, project, monkeypatch):
    a = _asset(session, project.id)
    f = _finding(session, project.id, a, cve="CVE-2024-9999",
                 severity="critical")
    _fake_feeds(monkeypatch, per_feed={
        "cisa_kev": [{"type": "cve", "value": "CVE-2024-9999",
                      "confidence": "high"}]})
    run = _run(session, project.id, feeds=["cisa_kev"])
    _exec(session, run.id)
    alerts = _alerts(session, project.id)
    assert len(alerts) == 1
    al = alerts[0]
    assert al.match_type == "direct"
    assert al.finding_id == f.id
    assert al.asset_id == a.id
    assert al.severity == "critical"


def test_unmatched_cve_indicator_no_alert(session, project, monkeypatch):
    """A KEV CVE with no matching finding stays an indicator only —
    feed volume must not flood triage."""
    _asset(session, project.id)
    _fake_feeds(monkeypatch, per_feed={
        "cisa_kev": [{"type": "cve", "value": "CVE-2020-0001",
                      "confidence": "high"}]})
    run = _run(session, project.id, feeds=["cisa_kev"])
    _exec(session, run.id)
    assert len(_indicators(session, project.id)) == 1
    assert _alerts(session, project.id) == []


def test_contextual_via_resolves_to(session, project, monkeypatch):
    """IP indicator matching an asset that a domain resolves to →
    contextual alert on the domain asset."""
    ip_a = _asset(session, project.id, identifier="203.0.113.10",
                  asset_type="ip")
    dom = _asset(session, project.id, identifier="www.example.com",
                 asset_type="subdomain")
    session.add(SecurityAssetRelationship(
        id=str(uuid.uuid4()), project_id=project.id,
        source_asset_id=dom.id, target_asset_id=ip_a.id,
        relationship_type="resolves_to",
        discovery_source="dns_records"))
    session.commit()
    _fake_feeds(monkeypatch, per_feed={
        "feodo": [{"type": "ip", "value": "203.0.113.10",
                   "confidence": "medium"}]})
    run = _run(session, project.id, feeds=["feodo"])
    _exec(session, run.id)
    alerts = _alerts(session, project.id)
    types = {(a.match_type, a.asset_id) for a in alerts}
    assert ("direct", ip_a.id) in types
    assert ("contextual", dom.id) in types


def test_weak_same_slash24(session, project, monkeypatch):
    _asset(session, project.id, identifier="198.51.100.5",
           asset_type="ip")
    _fake_feeds(monkeypatch, per_feed={
        "feodo": [{"type": "ip", "value": "198.51.100.200",
                   "confidence": "medium"}]})
    run = _run(session, project.id, feeds=["feodo"])
    _exec(session, run.id)
    alerts = _alerts(session, project.id)
    assert len(alerts) == 1
    assert alerts[0].match_type == "weak"
    assert alerts[0].confidence == "low"


def test_weak_hash_indicator(session, project, monkeypatch):
    _fake_feeds(monkeypatch, per_feed={
        "urlhaus": [{"type": "hash",
                     "value": "a" * 64, "confidence": "medium"}]})
    run = _run(session, project.id, feeds=["urlhaus"])
    _exec(session, run.id)
    alerts = _alerts(session, project.id)
    assert len(alerts) == 1
    assert alerts[0].match_type == "weak"
    assert alerts[0].asset_id is None


def test_unmatched_ip_no_alert(session, project, monkeypatch):
    _asset(session, project.id, identifier="192.0.2.1",
           asset_type="ip")
    _fake_feeds(monkeypatch, per_feed={
        "feodo": [{"type": "ip", "value": "203.0.113.99",
                   "confidence": "medium"}]})
    run = _run(session, project.id, feeds=["feodo"])
    _exec(session, run.id)
    assert _alerts(session, project.id) == []


def test_correlation_dedup_across_runs(session, project, monkeypatch):
    _fake_feeds(monkeypatch, per_feed={
        "feodo": [{"type": "ip", "value": "192.0.2.55",
                   "confidence": "medium"}]})
    _asset(session, project.id, identifier="192.0.2.55",
           asset_type="ip")
    for _ in range(2):
        run = _run(session, project.id, feeds=["feodo"])
        _exec(session, run.id)
    alerts = _alerts(session, project.id)
    assert len(alerts) == 1


def test_suppressed_alert_not_resurrected(session, project, monkeypatch):
    _fake_feeds(monkeypatch, per_feed={
        "feodo": [{"type": "ip", "value": "192.0.2.77",
                   "confidence": "medium"}]})
    _asset(session, project.id, identifier="192.0.2.77",
           asset_type="ip")
    run = _run(session, project.id, feeds=["feodo"])
    _exec(session, run.id)
    al = _alerts(session, project.id)[0]
    from app.security import threatintel as ti
    ti.set_alert_status(session, al, status="false_positive",
                        suppression_reason="known honeypot IP",
                        actor="t")
    session.commit()
    run2 = _run(session, project.id, feeds=["feodo"])
    _exec(session, run2.id)
    session.refresh(al)
    assert al.status == "false_positive"
    assert al.suppression_reason == "known honeypot IP"


def test_alert_status_validation(session, project, monkeypatch):
    _fake_feeds(monkeypatch, per_feed={
        "feodo": [{"type": "ip", "value": "192.0.2.88",
                   "confidence": "medium"}]})
    _asset(session, project.id, identifier="192.0.2.88",
           asset_type="ip")
    run = _run(session, project.id, feeds=["feodo"])
    _exec(session, run.id)
    al = _alerts(session, project.id)[0]
    from app.security import threatintel as ti
    with pytest.raises(Exception):
        ti.set_alert_status(session, al, status="bogus")
    with pytest.raises(Exception):
        ti.set_alert_status(session, al, status="suppressed")
    ti.set_alert_status(session, al, status="acknowledged",
                        actor="analyst1")
    session.commit()
    assert al.status == "acknowledged"
    assert al.acknowledged_by == "analyst1"
    assert al.acknowledged_at is not None


# ── attack-surface analysis ───────────────────────────────────────────────


def test_exposure_analysis_aggregates(session, project, monkeypatch):
    a = _asset(session, project.id, identifier="app.example.com",
               asset_type="subdomain")
    _finding(session, project.id, a, cve="CVE-2024-1",
             severity="critical")
    _fake_feeds(monkeypatch, per_feed={
        "feodo": [{"type": "ip", "value": "app.example.com",
                   "confidence": "medium"}]})
    # domain indicator matching the subdomain asset
    _fake_feeds(monkeypatch, per_feed={
        "urlhaus": [{"type": "domain", "value": "app.example.com",
                     "confidence": "medium"}]})
    run = _run(session, project.id, feeds=["urlhaus"])
    _exec(session, run.id)
    from app.security import threatintel as ti
    exp = ti.exposure_analysis(session, project.id)
    assert exp["totals"]["exposed_assets"] >= 1
    assert exp["totals"]["open_vuln_findings"] == 1
    assert exp["vuln_findings_by_severity"]["critical"] == 1
    assert exp["totals"]["active_indicators"] >= 1
    assert exp["totals"]["open_threat_alerts"] >= 1
    assert exp["alerts_by_match_type"]["direct"] >= 1
    rows = {r["identifier"]: r for r in exp["asset_exposure"]}
    assert rows["app.example.com"]["vuln_findings"] == 1
    assert rows["app.example.com"]["worst_vuln_severity"] == "critical"


# ── isolation ─────────────────────────────────────────────────────────────


def test_cross_project_isolation(session, project, monkeypatch):
    other = Project(name="s145o-" + uuid.uuid4().hex[:8],
                    slug="s145o-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    _fake_feeds(monkeypatch, per_feed={
        "feodo": [{"type": "ip", "value": "192.0.2.99",
                   "confidence": "medium"}]})
    _asset(session, project.id, identifier="192.0.2.99",
           asset_type="ip")
    run = _run(session, project.id, feeds=["feodo"])
    _exec(session, run.id)
    # other project: nothing
    assert _indicators(session, other.id) == []
    assert _alerts(session, other.id) == []
    # and its own sync is independent
    run2 = _run(session, other.id, feeds=["feodo"])
    _exec(session, run2.id)
    assert len(_indicators(session, other.id)) == 1
    # other's indicator produces no alert (no matching asset there)
    assert _alerts(session, other.id) == []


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


def test_api_threat_flow(session, monkeypatch):
    _fake_feeds(monkeypatch, per_feed={
        "feodo": [{"type": "ip", "value": "192.0.2.123",
                   "confidence": "medium"}]})
    slug = "s145api-" + uuid.uuid4().hex[:8]
    p = Project(name=slug, slug=slug, owner="default")
    session.add(p); session.commit()
    _asset(session, p.id, identifier="192.0.2.123", asset_type="ip")

    base = f"/api/v1/projects/{p.id}/security"
    with _client() as client:
        feeds = client.get(f"{base}/threat/feeds")
        assert feeds.status_code == 200
        assert {f["id"] for f in feeds.json()["items"]} >= {
            "cisa_kev", "urlhaus", "feodo"}

        sync = client.post(f"{base}/threat/syncs",
                           json={"feeds": ["feodo"]})
        assert sync.status_code == 201, sync.text
        rid = sync.json()["id"]
        assert sync.json()["status"] == "requested"

        from app.security import threatintel as ti
        ti.execute_threat_sync(session, rid)
        session.commit()

        inds = client.get(f"{base}/threat/indicators",
                          params={"indicator_type": "ip"})
        assert inds.status_code == 200
        assert inds.json()["total"] == 1
        assert inds.json()["items"][0]["value"] == "192.0.2.123"

        alerts = client.get(f"{base}/threat/alerts")
        assert alerts.status_code == 200
        assert alerts.json()["total"] == 1
        aid = alerts.json()["items"][0]["id"]
        assert alerts.json()["items"][0]["match_type"] == "direct"

        detail = client.get(f"{base}/threat/alerts/{aid}")
        assert detail.status_code == 200
        assert detail.json()["indicator"]["source"] == "feodo"

        patch = client.patch(f"{base}/threat/alerts/{aid}",
                             json={"status": "acknowledged"})
        assert patch.status_code == 200
        assert patch.json()["status"] == "acknowledged"

        bad = client.patch(f"{base}/threat/alerts/{aid}",
                           json={"status": "suppressed"})
        assert bad.status_code in (400, 409, 422)

        exp = client.get(f"{base}/threat/exposure")
        assert exp.status_code == 200
        assert exp.json()["totals"]["active_indicators"] == 1

        export = client.get(f"{base}/threat/export")
        assert export.status_code == 200
        assert export.json()["indicator_count"] == 1
        assert export.json()["alert_count"] == 1

        listing = client.get(f"{base}/threat/syncs")
        assert listing.json()["total"] >= 1

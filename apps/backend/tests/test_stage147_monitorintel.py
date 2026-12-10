"""Stage 14.7 security monitoring & incident intelligence tests.

Deterministic fixtures — network probes are monkeypatched; no live
traffic. Covers schedule enforcement, authorization expiry,
cancellation, event dedup, incident transitions, source-outage
handling, restart recovery and project isolation.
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
    JobSchedule,
    Project,
    SecurityAuthorizationScope,
    SecurityConfigFinding,
    SecurityFinding,
    SecurityIncident,
    SecurityMonitorEvent,
    SecurityMonitorRun,
    SecurityRiskItem,
    SecuritySoftwareComponent,
    SecurityThreatAlert,
    SecurityThreatIndicator,
)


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
    p = Project(name="s147-" + uuid.uuid4().hex[:8],
                slug="s147-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p)
    session.commit()
    session.refresh(p)
    yield p


def _asset(session, project_id, identifier="app.example.com",
           asset_type="subdomain", scope_id=None, **meta):
    from app.security import discovery as disc
    a, _ = disc.upsert_asset(
        session, project_id, asset_type=asset_type,
        identifier=identifier, source="user_provided",
        scope_id=scope_id, metadata=meta or None, actor="t")
    session.commit()
    return a


def _scope(session, project_id, status="active",
           expires_at=None, targets=None):
    from app.security import service as sec
    sc = sec.create_scope(
        session, project_id, name="mon-" + uuid.uuid4().hex[:6],
        authorized_targets=targets or [
            {"type": "domain", "value": "example.com"}],
        permitted_types=["monitoring", "discovery", "assessment"],
        expires_at=expires_at, actor="t")
    if status != "pending":
        sec.transition_scope(session, sc, "approve", "t")
        if status == "suspended":
            sec.transition_scope(session, sc, "suspend", "t")
        elif status == "revoked":
            sec.transition_scope(session, sc, "revoke", "t")
    session.commit()
    return sc


def _run(session, project_id, config=None, trigger="manual",
         schedule_name=None):
    from app.security import monitorintel as mi
    r = mi.request_monitor_run(
        session, project_id, config=config or {}, trigger=trigger,
        schedule_name=schedule_name, actor="tester")
    session.commit()
    return r


def _exec(session, run_id):
    from app.security import monitorintel as mi
    res = mi.execute_monitor_run(session, run_id)
    session.commit()
    return res


def _events(session, project_id, **kw):
    q = select(SecurityMonitorEvent).where(
        SecurityMonitorEvent.project_id == project_id)
    for k, v in kw.items():
        q = q.where(getattr(SecurityMonitorEvent, k) == v)
    return session.scalars(q.order_by(
        SecurityMonitorEvent.created_at)).all()


def _mk_schedule(session, project_id, name="mon-daily",
                 interval=3600, payload=None, enabled=True):
    s = JobSchedule(
        id=str(uuid.uuid4()), project_id=project_id, name=name,
        job_type="security.monitor.run",
        payload_json=payload or {"schedule_name": name},
        interval_seconds=interval,
        next_run_at=datetime.now(timezone.utc)
        - timedelta(seconds=1),
        enabled=enabled, created_by="t")
    session.add(s)
    session.commit()
    return s


# ── baseline + change detection ───────────────────────────────────────────


def test_baseline_run_completes_without_events(session, project):
    from app.security import monitorintel as mi
    _asset(session, project.id)
    run = _run(session, project.id)
    res = _exec(session, run.id)
    assert res["status"] == "completed"
    assert res["stats"]["baseline"] is True
    assert res["stats"]["dimensions_ok"] == len(mi.DEFAULT_DIMENSIONS)
    # baseline emits no diff events (no cert data without network dim)
    assert _events(session, project.id) == []


def test_new_exposed_asset_emits_event_once(session, project):
    run1 = _run(session, project.id)
    _exec(session, run1.id)
    # new exposed asset appears
    _asset(session, project.id, identifier="new.example.com",
           asset_type="domain")
    run2 = _run(session, project.id)
    res = _exec(session, run2.id)
    evs = _events(session, project.id,
                  event_type="asset_exposed")
    assert len(evs) == 1
    assert "new.example.com" in evs[0].title
    assert res["stats"]["events_created"] == 1
    # third run — same asset still present → dedup, no new event
    run3 = _run(session, project.id)
    _exec(session, run3.id)
    assert len(_events(session, project.id,
                       event_type="asset_exposed")) == 1
    ev = _events(session, project.id, event_type="asset_exposed")[0]
    assert ev.occurrences >= 1


def test_unexposed_asset_no_event(session, project):
    run1 = _run(session, project.id)
    _exec(session, run1.id)
    # internal-only type is not in EXPOSED_ASSET_TYPES
    _asset(session, project.id, identifier="db.internal",
           asset_type="service", exposed=False)
    run2 = _run(session, project.id)
    _exec(session, run2.id)
    assert _events(session, project.id,
                   event_type="asset_exposed") == []


def test_vuln_confirmed_event(session, project):
    asset = _asset(session, project.id)
    f = SecurityFinding(
        id=str(uuid.uuid4()), project_id=project.id, asset_id=asset.id,
        cve_id="CVE-2024-9999", vuln_id="CVE-2024-9999",
        state="needs_verification", severity="high", status="open",
        confidence="low", source="nvd")
    session.add(f)
    session.commit()
    run1 = _run(session, project.id)
    _exec(session, run1.id)  # baseline sees needs_verification
    f.state = "confirmed"
    f.confidence = "high"
    session.commit()
    run2 = _run(session, project.id)
    _exec(session, run2.id)
    evs = _events(session, project.id,
                  event_type="vuln_confirmed")
    assert len(evs) == 1
    assert evs[0].refs_json["cve"] == "CVE-2024-9999"
    assert evs[0].severity == "high"


def test_threat_alert_event(session, project):
    asset = _asset(session, project.id)
    r0 = _run(session, project.id)
    _exec(session, r0.id)  # baseline
    ind = SecurityThreatIndicator(
        id=str(uuid.uuid4()), project_id=project.id,
        indicator_type="ip", value="192.0.2.9", source="feodo",
        confidence="medium", status="active")
    session.add(ind)
    session.flush()
    alert = SecurityThreatAlert(
        id=str(uuid.uuid4()), project_id=project.id,
        indicator_id=ind.id, asset_id=asset.id, match_type="direct",
        severity="high", confidence="medium", status="open",
        title="c2 match", source="feodo", dedup_key=uuid.uuid4().hex)
    session.add(alert)
    session.commit()
    run1 = _run(session, project.id)
    _exec(session, run1.id)
    assert len(_events(session, project.id,
                       event_type="threat_match")) == 1


def test_config_regression_event(session, project):
    asset = _asset(session, project.id)
    cf = SecurityConfigFinding(
        id=str(uuid.uuid4()), project_id=project.id, asset_id=asset.id,
        check_id="http.security_headers", result="passed",
        severity="medium", confidence="high", status="open")
    session.add(cf)
    session.commit()
    run1 = _run(session, project.id)
    _exec(session, run1.id)
    assert _events(session, project.id,
                   event_type="config_regression") == []
    cf.result = "failed"
    session.commit()
    run2 = _run(session, project.id)
    _exec(session, run2.id)
    evs = _events(session, project.id,
                  event_type="config_regression")
    assert len(evs) == 1
    assert "failed" in evs[0].detail


def test_remediation_reopened_event(session, project):
    asset = _asset(session, project.id)
    f = SecurityFinding(
        id=str(uuid.uuid4()), project_id=project.id, asset_id=asset.id,
        cve_id="CVE-2024-5555", vuln_id="CVE-2024-5555",
        state="confirmed", severity="high", status="open",
        confidence="high", source="nvd")
    session.add(f)
    session.flush()
    item = SecurityRiskItem(
        id=str(uuid.uuid4()), project_id=project.id,
        source_type="vuln_finding", source_id=f.id, asset_id=asset.id,
        title="t", severity="high", confidence="high", score=55.0,
        band="high", status="resolved")
    session.add(item)
    session.commit()
    run1 = _run(session, project.id)
    _exec(session, run1.id)
    item.status = "reopened"
    session.commit()
    run2 = _run(session, project.id)
    _exec(session, run2.id)
    evs = _events(session, project.id,
                  event_type="remediation_reopened")
    assert len(evs) == 1
    assert evs[0].severity == "high"


def test_software_change_tracked_not_evented(session, project):
    asset = _asset(session, project.id)
    comp = SecuritySoftwareComponent(
        id=str(uuid.uuid4()), project_id=project.id, asset_id=asset.id,
        vendor="openssl", product="openssl", version="1.1.1w",
        version_confidence="high", detection_source="manual")
    session.add(comp)
    session.commit()
    run1 = _run(session, project.id)
    _exec(session, run1.id)
    comp.version = "3.0.0"
    session.commit()
    run2 = _run(session, project.id)
    res = _exec(session, run2.id)
    assert res["stats"]["changes"] >= 1
    assert _events(session, project.id) == []


# ── dedup / event triage ──────────────────────────────────────────────────


def test_event_dedup_across_runs(session, project):
    run0 = _run(session, project.id)
    _exec(session, run0.id)  # baseline
    _asset(session, project.id, identifier="dup.example.com",
           asset_type="domain")
    for _ in range(2):
        r = _run(session, project.id)
        _exec(session, r.id)
    # change fires once on first post-baseline run; second run has no
    # new diff — and even a repeated emit would dedup on the live key
    evs = _events(session, project.id, event_type="asset_exposed")
    assert len(evs) == 1


def _vuln(session, project_id, asset, cve, state="needs_verification"):
    f = SecurityFinding(
        id=str(uuid.uuid4()), project_id=project_id, asset_id=asset.id,
        cve_id=cve, vuln_id=cve, state=state, severity="high",
        status="open", confidence="low", source="nvd")
    session.add(f)
    session.commit()
    return f


def test_event_acknowledge_resolve(session, project):
    from app.security import monitorintel as mi
    asset = _asset(session, project.id)
    f = _vuln(session, project.id, asset, "CVE-2024-7777")
    r0 = _run(session, project.id)
    _exec(session, r0.id)  # baseline
    f.state = "confirmed"
    session.commit()
    r1 = _run(session, project.id)
    _exec(session, r1.id)
    evs = _events(session, project.id,
                  event_type="vuln_confirmed")
    assert len(evs) == 1
    ev = evs[0]
    mi.set_event_status(session, ev, "acknowledge", "operator")
    session.commit()
    assert ev.status == "acknowledged"
    # acknowledged events still occupy the live dedup slot
    mi.set_event_status(session, ev, "resolve", "operator",
                        note="accepted risk")
    session.commit()
    assert ev.status == "resolved"
    # condition flips away then returns → NEW event row (history kept)
    f.state = "needs_verification"
    session.commit()
    r2 = _run(session, project.id)
    _exec(session, r2.id)
    f.state = "confirmed"
    session.commit()
    r3 = _run(session, project.id)
    _exec(session, r3.id)
    all_evs = _events(session, project.id,
                      event_type="vuln_confirmed")
    assert len(all_evs) == 2
    live = [e for e in all_evs if e.status == "open"]
    assert len(live) == 1
    # invalid transitions
    with pytest.raises(Exception):
        mi.set_event_status(session, ev, "acknowledge", "x")


# ── schedules ─────────────────────────────────────────────────────────────


def test_duplicate_run_rejected(session, project):
    from app.core.errors import ConflictError
    from app.security import monitorintel as mi
    r = _run(session, project.id)
    with pytest.raises(ConflictError):
        mi.request_monitor_run(session, project.id, actor="t")
    session.rollback()


def test_cancel_requested_run(session, project):
    from app.security import monitorintel as mi
    r = _run(session, project.id)
    mi.cancel_monitor_run(session, r, "op")
    session.commit()
    assert r.status == "cancelled"
    res = _exec(session, r.id)
    assert res["status"] == "cancelled"


def test_scheduled_payload_creates_run(session, project):
    from app.security import monitorintel as mi
    payload = {"schedule_name": "mon-hourly",
               "dimensions": ["assets", "vuln_findings"]}
    res = mi.execute_scheduled(session, project.id, payload,
                               job_id="job-1")
    session.commit()
    assert res["status"] == "completed"
    runs = session.scalars(select(SecurityMonitorRun).where(
        SecurityMonitorRun.project_id == project.id)).all()
    assert len(runs) == 1
    assert runs[0].trigger == "scheduled"
    assert runs[0].schedule_name == "mon-hourly"
    # second scheduled tick while none active → new run
    res2 = mi.execute_scheduled(session, project.id, payload)
    session.commit()
    assert res2["status"] == "completed"


def test_scheduled_skips_when_run_active(session, project):
    from app.security import monitorintel as mi
    _run(session, project.id)  # active manual run
    res = mi.execute_scheduled(
        session, project.id, {"schedule_name": "s"})
    assert res["status"] == "skipped"
    assert res["reason"] == "active_run_exists"


def test_scope_expiry_blocks_and_disables_schedule(session, project):
    scope = _scope(session, project.id,
                   expires_at=datetime.now(timezone.utc)
                   - timedelta(hours=1))
    # force-expire: create_scope sets pending; approve then time passes
    sched = _mk_schedule(
        session, project.id, name="expiring",
        payload={"schedule_name": "expiring",
                 "scope_id": scope.id})
    run = _run(session, project.id,
               config={"scope_id": scope.id,
                       "dimensions": ["assets", "network"]},
               trigger="scheduled", schedule_name="expiring")
    res = _exec(session, run.id)
    assert res["status"] == "blocked"
    assert "scope not active" in res["reason"]
    session.refresh(sched)
    assert sched.enabled is False
    session.delete(sched)
    session.commit()


def test_revoked_scope_blocks(session, project):
    scope = _scope(session, project.id)
    from app.security import service as sec
    sec.transition_scope(session, scope, "revoke", "t")
    session.commit()
    run = _run(session, project.id,
               config={"scope_id": scope.id})
    res = _exec(session, run.id)
    assert res["status"] == "blocked"
    assert "revoked" in res["reason"]


def test_no_scope_means_no_network_dimension(session, project):
    from app.security import monitorintel as mi
    run = _run(session, project.id,
               config={"dimensions": ["assets", "network"]})
    # request_monitor_run strips network without scope
    assert "network" not in run.config_json["dimensions"]
    res = _exec(session, run.id)
    assert res["status"] == "completed"


def test_network_dimension_with_scope_and_probes(
        session, project, monkeypatch):
    from app.security import configassess, monitorintel as mi
    scope = _scope(session, project.id)
    _asset(session, project.id, identifier="probe.example.com",
           asset_type="domain", scope_id=scope.id)
    monkeypatch.setattr(
        configassess, "_dns_query",
        lambda name, qtype: {"answers": [
            {"type": 1, "data": "93.184.216.34"}],
            "status": 200, "error": None})
    soon = (datetime.now(timezone.utc) + timedelta(days=10)
            ).strftime("%b %d %H:%M:%S %Y GMT")
    monkeypatch.setattr(
        configassess, "_tls_probe",
        lambda host, port=443: {
            "ok": True, "verified": True, "tls_version": "TLSv1.3",
            "cipher": "TLS_AES", "cert": {"notAfter": soon},
            "cert_verify_error": None, "error": None})
    run = _run(session, project.id,
               config={"scope_id": scope.id,
                       "dimensions": ["assets", "network"]})
    res = _exec(session, run.id)
    assert res["status"] == "completed"
    assert res["stats"]["entities"]["network"] == 1
    evs = _events(session, project.id, event_type="cert_expiry")
    assert len(evs) == 1
    assert evs[0].severity == "medium"  # 10 days → medium


def test_probe_failure_is_not_disappearance(session, project,
                                            monkeypatch):
    """A source outage marks the dimension error — other dimensions
    still diff normally and no disappearance events fire."""
    from app.security import configassess, monitorintel as mi
    scope = _scope(session, project.id)
    _asset(session, project.id, identifier="flaky.example.com",
           asset_type="domain", scope_id=scope.id)
    monkeypatch.setattr(
        configassess, "_dns_query",
        lambda n, q: {"answers": [], "status": 200, "error": None})
    monkeypatch.setattr(
        configassess, "_tls_probe",
        lambda h, p=443: {"ok": False, "verified": False,
                          "tls_version": None, "cipher": None,
                          "cert": {}, "cert_verify_error": None,
                          "error": "timeout"})
    run1 = _run(session, project.id,
                config={"scope_id": scope.id,
                        "dimensions": ["assets", "network"]})
    _exec(session, run1.id)
    # now the whole network dimension fails (collector raises)
    def boom(*a, **k):
        raise RuntimeError("doh endpoint down")
    monkeypatch.setattr(mi, "_obs_network", boom)
    run2 = _run(session, project.id,
                config={"scope_id": scope.id,
                        "dimensions": ["assets", "network"]})
    res = _exec(session, run2.id)
    assert res["status"] == "partial"
    assert res["stats"]["dimensions_error"] == 1
    # network diff skipped entirely — no removals, no dns_change spam
    assert not any(c["dimension"] == "network"
                   for c in res["stats"]["change_sample"])
    assert _events(session, project.id) == []


# ── incidents ─────────────────────────────────────────────────────────────


def _incident(session, project_id, **kw):
    from app.security import monitorintel as mi
    inc = mi.create_incident(
        session, project_id, title=kw.pop("title", "Suspicious activity"),
        severity=kw.pop("severity", "high"), actor="tester", **kw)
    session.commit()
    return inc


def test_incident_lifecycle(session, project):
    from app.security import monitorintel as mi
    inc = _incident(session, project.id, owner="alice",
                    summary="investigating IOC match")
    assert inc.status == "open"
    mi.transition_incident(session, inc, "investigate", "bob")
    session.commit()
    assert inc.status == "investigating"
    mi.transition_incident(session, inc, "contain", "bob",
                           note="blocked egress")
    session.commit()
    assert inc.status == "contained"
    mi.transition_incident(session, inc, "resolve", "bob",
                           resolution_notes="eradicated, monitored")
    session.commit()
    assert inc.status == "resolved"
    assert inc.resolved_by == "bob"
    mi.transition_incident(session, inc, "close", "bob")
    session.commit()
    assert inc.status == "closed"
    # closed → reopen allowed to investigating
    mi.transition_incident(session, inc, "reopen", "bob")
    session.commit()
    assert inc.status == "investigating"
    assert inc.resolved_at is None


def test_incident_invalid_transition(session, project):
    from app.core.errors import ConflictError
    from app.security import monitorintel as mi
    inc = _incident(session, project.id)
    with pytest.raises(ConflictError):
        mi.transition_incident(session, inc, "close", "x")
    session.rollback()


def test_incident_notes_assign_link(session, project):
    from app.security import monitorintel as mi
    asset = _asset(session, project.id)
    inc = _incident(session, project.id)
    mi.add_incident_note(session, inc, "ana", "checked logs, nothing")
    session.commit()
    mi.assign_incident(session, inc, "carol", "mgr")
    session.commit()
    assert inc.owner == "carol"
    mi.link_incident(session, inc, "ana",
                     {"asset_ids": [asset.id, "bogus-id"]})
    session.commit()
    assert inc.related_json["asset_ids"] == [asset.id]
    # timeline has created + note + assignment + link
    from app.database.models import SecurityIncidentEvent
    kinds = [e.kind for e in session.scalars(
        select(SecurityIncidentEvent).where(
            SecurityIncidentEvent.incident_id == inc.id)
        .order_by(SecurityIncidentEvent.created_at))]
    assert kinds == ["created", "note", "assignment", "link"]


def test_incident_does_not_imply_compromise(session, project):
    inc = _incident(session, project.id, title="IOC correlation review")
    assert inc.status == "open"
    assert "compromised" not in (inc.summary or "").lower()


# ─) isolation + recovery ──────────────────────────────────────────────────


def test_project_isolation(session, project):
    p2 = Project(name="s147b-" + uuid.uuid4().hex[:8],
                 slug="s147b-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p2)
    session.commit()
    # baselines for both projects
    r1 = _run(session, project.id)
    _exec(session, r1.id)
    r2 = _run(session, p2.id)
    _exec(session, r2.id)
    # new exposed asset appears only in project 1
    _asset(session, project.id, identifier="iso-a.example.com",
           asset_type="domain")
    r3 = _run(session, project.id)
    _exec(session, r3.id)
    evs1 = _events(session, project.id)
    evs2 = _events(session, p2.id)
    exposed1 = [e for e in evs1 if e.event_type == "asset_exposed"]
    assert len(exposed1) == 1
    assert "iso-a" in exposed1[0].title
    assert _events(session, p2.id) == []
    # incidents/events of one project invisible to the other via API
    # scoping is enforced by project_id filters (verified in routes)
    inc1 = _incident(session, project.id, title="p1 incident")
    assert inc1.project_id == project.id


def test_restart_recovery_reexecutes(session, project):
    """A run left 'requested'/'running' by a crashed worker can be
    executed again — terminal guard only blocks finished runs."""
    from app.security import monitorintel as mi
    run = _run(session, project.id)
    # simulate crash: status stuck at running
    run.status = "running"
    run.started_at = datetime.now(timezone.utc)
    session.commit()
    res = mi.execute_monitor_run(session, run.id)
    session.commit()
    assert res["status"] == "completed"
    # terminal run cannot re-execute
    res2 = mi.execute_monitor_run(session, run.id)
    assert res2["status"] == "completed"
    assert res2.get("reason") == "already terminal"


def test_monitor_version_recorded(session, project):
    from app.security import monitorintel as mi
    run = _run(session, project.id)
    res = _exec(session, run.id)
    assert res["stats"]["version"] == mi.MONITOR_VERSION

"""Stage 14.8 autonomous defensive operations tests.

Workflow orchestration, bounded autonomy levels, human-approval
gates, cancellation, kill-switch behavior, reporting and project
isolation. Step executors are monkeypatched where they would touch
the network; the report step runs for real (read-only DB aggregation).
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
    SecurityApproval,
    SecurityAsset,
    SecurityAuthorizationScope,
    SecurityAuditEvent,
    SecurityReport,
    SecurityWorkflow,
    SecurityWorkflowStep,
)

ALL_PERMITTED = [
    "asset_import", "dns_discovery", "ct_discovery",
    "domain_metadata", "web_metadata", "security_discovery",
    "security_vuln_scan", "security_config_assessment",
]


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
    p = Project(name="s148-" + uuid.uuid4().hex[:8],
                slug="s148-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p)
    session.commit()
    session.refresh(p)
    yield p


def _scope(session, project_id, permitted=None, status="active",
           expires_at=None):
    from app.security import service as sec
    sc = sec.create_scope(
        session, project_id, name="wf-" + uuid.uuid4().hex[:6],
        authorized_targets=[{"type": "domain", "value": "example.com"}],
        permitted_types=permitted or ALL_PERMITTED,
        expires_at=expires_at, actor="t")
    if status != "pending":
        sec.transition_scope(session, sc, "approve", "t")
    session.commit()
    return sc


def _wf(session, project_id, scope_id=None, steps=None, **kw):
    from app.security import workflow as wfmod
    w = wfmod.request_workflow(
        session, project_id, scope_id=scope_id, steps=steps,
        actor="tester", **kw)
    session.commit()
    return w


def _exec(session, workflow_id):
    from app.security import workflow as wfmod
    res = wfmod.execute_workflow(session, workflow_id)
    session.commit()
    return res


def _steps(session, workflow_id):
    return session.scalars(
        select(SecurityWorkflowStep).where(
            SecurityWorkflowStep.workflow_id == workflow_id)
        .order_by(SecurityWorkflowStep.seq)).all()


@pytest.fixture
def fake_executors(monkeypatch):
    """Replace the six pipeline executors with deterministic fakes;
    the report step still runs for real."""
    from app.security import workflow as wfmod
    calls = []

    def _mk(name, status="completed"):
        def fake(session, wf, params):
            calls.append((name, wf.id))
            return (f"fake-{name}-{uuid.uuid4().hex[:6]}",
                    f"{name}_run", status)
        return fake

    for step in ("discovery", "vuln_scan", "config_assessment",
                 "threat_sync", "risk_sync", "monitor"):
        monkeypatch.setitem(wfmod._STEP_EXECUTORS, step, _mk(step))
    return calls


# ── request / structure ────────────────────────────────────────────────────


def test_request_creates_canonical_steps(session, project):
    scope = _scope(session, project.id)
    w = _wf(session, project.id, scope_id=scope.id,
            steps=["report", "discovery", "risk_sync"])
    steps = _steps(session, w.id)
    assert [s.step for s in steps] == ["discovery", "risk_sync",
                                       "report"]
    assert w.status == "pending"
    assert w.autonomy_level == "manual"


def test_request_rejects_unknown_step(session, project):
    from app.security import workflow as wfmod
    from app.core.errors import ConflictError
    with pytest.raises(ConflictError):
        _wf(session, project.id, steps=["discovery", "explode"])


def test_request_rejects_second_active_workflow(session, project):
    from app.core.errors import ConflictError
    _wf(session, project.id)
    with pytest.raises(ConflictError) as ei:
        _wf(session, project.id)
    assert ei.value.code == "workflow_active"


def test_request_rejects_inactive_scope(session, project):
    from app.core.errors import ConflictError
    sc = _scope(session, project.id, status="pending")
    with pytest.raises(ConflictError) as ei:
        _wf(session, project.id, scope_id=sc.id)
    assert ei.value.code == "scope_not_active"


def test_request_rejects_other_project_scope(session, project):
    from app.core.errors import NotFoundError
    p2 = Project(name="s148b-" + uuid.uuid4().hex[:6],
                 slug="s148b-" + uuid.uuid4().hex[:6], owner="test")
    session.add(p2); session.commit()
    sc = _scope(session, p2.id)
    with pytest.raises(NotFoundError):
        _wf(session, project.id, scope_id=sc.id)


def test_kill_switch_blocks_request(session, project):
    from app.core.errors import ConflictError
    project.metadata_json = {"security_disabled": True}
    session.commit()
    with pytest.raises(ConflictError) as ei:
        _wf(session, project.id)
    assert ei.value.code == "security_disabled"


# ── execution ──────────────────────────────────────────────────────────────


def test_full_workflow_completes(session, project, fake_executors):
    scope = _scope(session, project.id)
    w = _wf(session, project.id, scope_id=scope.id)
    res = _exec(session, w.id)
    assert res["status"] == "completed"
    statuses = {s.step: s.status for s in _steps(session, w.id)}
    assert all(v == "completed" for v in statuses.values())
    assert w.report_id is not None
    rep = session.get(SecurityReport, w.report_id)
    assert rep is not None and rep.project_id == project.id
    assert rep.report_json["report_version"] == "sec-report-v1"


def test_partial_step_marks_workflow_partial(session, project,
                                              fake_executors,
                                              monkeypatch):
    from app.security import workflow as wfmod
    monkeypatch.setitem(
        wfmod._STEP_EXECUTORS, "vuln_scan",
        lambda s, w, p: ("r1", "vuln_scan_run", "partial"))
    scope = _scope(session, project.id)
    w = _wf(session, project.id, scope_id=scope.id,
            steps=["discovery", "vuln_scan", "report"])
    res = _exec(session, w.id)
    assert res["status"] == "partial"


def test_blocked_step_from_gate(session, project, fake_executors,
                                monkeypatch):
    from app.security import workflow as wfmod
    from app.core.errors import ConflictError

    def boom(session, w, p):
        raise ConflictError("denied", code="assessment_blocked")
    monkeypatch.setitem(wfmod._STEP_EXECUTORS, "discovery", boom)
    scope = _scope(session, project.id)
    w = _wf(session, project.id, scope_id=scope.id,
            steps=["discovery", "threat_sync"])
    res = _exec(session, w.id)
    # discovery blocked, threat_sync (public) still ran → partial
    assert res["status"] == "partial"
    st = {s.step: s.status for s in _steps(session, w.id)}
    assert st["discovery"] == "blocked"
    assert st["threat_sync"] == "completed"


def test_idempotent_rerun(session, project, fake_executors):
    scope = _scope(session, project.id)
    w = _wf(session, project.id, scope_id=scope.id,
            steps=["threat_sync"])
    _exec(session, w.id)
    n_calls = len(fake_executors)
    res = _exec(session, w.id)
    assert res["status"] == "completed"
    assert len(fake_executors) == n_calls  # no re-execution


def test_scope_expiry_blocks_scope_steps(session, project,
                                         fake_executors):
    # request while active, then let the scope expire before execution
    scope = _scope(session, project.id,
                   expires_at=datetime.now(timezone.utc)
                   + timedelta(hours=1))
    w = _wf(session, project.id, scope_id=scope.id,
            steps=["discovery", "threat_sync", "report"])
    scope.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    session.commit()
    res = _exec(session, w.id)
    st = {s.step: s.status for s in _steps(session, w.id)}
    assert st["discovery"] == "blocked"
    assert st["threat_sync"] == "completed"
    assert res["status"] == "partial"


def test_cancel_before_execute(session, project, fake_executors):
    from app.security import workflow as wfmod
    w = _wf(session, project.id, steps=["threat_sync"])
    wfmod.cancel_workflow(session, w, "tester")
    session.commit()
    res = _exec(session, w.id)
    assert res["status"] == "cancelled"
    assert fake_executors == []


def test_cancel_marks_remaining_skipped(session, project,
                                         fake_executors,
                                         monkeypatch):
    from app.security import workflow as wfmod

    def cancel_mid(session, w, p):
        wfmod.cancel_workflow(session, w, "tester")
        session.commit()
        return ("r", "discovery_run", "completed")
    monkeypatch.setitem(wfmod._STEP_EXECUTORS, "discovery",
                        cancel_mid)
    scope = _scope(session, project.id)
    w = _wf(session, project.id, scope_id=scope.id,
            steps=["discovery", "threat_sync"])
    res = _exec(session, w.id)
    assert res["status"] == "cancelled"
    st = {s.step: s.status for s in _steps(session, w.id)}
    assert st["discovery"] == "completed"
    assert st["threat_sync"] == "cancelled"


def test_kill_switch_halts_execution(session, project, fake_executors,
                                     monkeypatch):
    from app.security import workflow as wfmod

    def disable_mid(session, w, p):
        proj = session.get(Project, w.project_id)
        proj.metadata_json = {"security_disabled": True}
        session.commit()
        return ("r", "discovery_run", "completed")
    monkeypatch.setitem(wfmod._STEP_EXECUTORS, "discovery",
                        disable_mid)
    scope = _scope(session, project.id)
    w = _wf(session, project.id, scope_id=scope.id,
            steps=["discovery", "threat_sync"])
    res = _exec(session, w.id)
    assert res["status"] == "blocked"
    st = {s.step: s.status for s in _steps(session, w.id)}
    assert st["threat_sync"] == "skipped"


# ── approval gates ─────────────────────────────────────────────────────────


def test_new_method_requires_approval(session, project,
                                      fake_executors):
    # scope permits everything EXCEPT the vuln scan type
    permitted = [t for t in ALL_PERMITTED
                 if t != "security_vuln_scan"]
    scope = _scope(session, project.id, permitted=permitted)
    w = _wf(session, project.id, scope_id=scope.id,
            steps=["vuln_scan", "report"])
    res = _exec(session, w.id)
    assert res["status"] == "awaiting_approval"
    assert res["approval_type"] == "new_method"
    st = {s.step: s.status for s in _steps(session, w.id)}
    assert st["vuln_scan"] == "awaiting_approval"
    ap = session.scalar(select(SecurityApproval).where(
        SecurityApproval.project_id == project.id,
        SecurityApproval.status == "pending"))
    assert ap is not None and ap.approval_type == "new_method"
    # executor never ran for the gated step
    assert all(c[0] != "vuln_scan" for c in fake_executors)


def test_approval_then_resume_completes(session, project,
                                        fake_executors):
    from app.security import workflow as wfmod
    permitted = [t for t in ALL_PERMITTED
                 if t != "security_vuln_scan"]
    scope = _scope(session, project.id, permitted=permitted)
    w = _wf(session, project.id, scope_id=scope.id,
            steps=["vuln_scan"])
    _exec(session, w.id)
    ap = session.scalar(select(SecurityApproval).where(
        SecurityApproval.project_id == project.id,
        SecurityApproval.status == "pending"))
    wfmod.decide_approval(session, ap.id, project.id,
                          decision="approved", actor="approver",
                          reason="authorized test")
    session.commit()
    res = _exec(session, w.id)  # resume — same entrypoint
    assert res["status"] == "completed"
    st = {s.step: s.status for s in _steps(session, w.id)}
    assert st["vuln_scan"] == "completed"
    # approval usage was audited
    ev = session.scalar(select(SecurityAuditEvent).where(
        SecurityAuditEvent.project_id == project.id,
        SecurityAuditEvent.event_type == "workflow_approval_used"))
    assert ev is not None


def test_rejected_approval_keeps_waiting(session, project,
                                         fake_executors):
    from app.security import workflow as wfmod
    permitted = [t for t in ALL_PERMITTED
                 if t != "security_vuln_scan"]
    scope = _scope(session, project.id, permitted=permitted)
    w = _wf(session, project.id, scope_id=scope.id,
            steps=["vuln_scan"])
    _exec(session, w.id)
    ap = session.scalar(select(SecurityApproval).where(
        SecurityApproval.project_id == project.id,
        SecurityApproval.status == "pending"))
    wfmod.decide_approval(session, ap.id, project.id,
                          decision="rejected", actor="approver",
                          reason="not authorized")
    session.commit()
    res = _exec(session, w.id)
    assert res["status"] == "awaiting_approval"


def test_expired_approval_cannot_decide(session, project):
    from app.security import workflow as wfmod
    from app.core.errors import ConflictError
    ap = wfmod.request_approval(
        session, project.id, approval_type="new_method",
        summary="test", payload={"a": 1}, ttl_hours=1)
    session.commit()
    ap.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    session.commit()
    with pytest.raises(ConflictError) as ei:
        wfmod.decide_approval(session, ap.id, project.id,
                              decision="approved", actor="x")
    assert ei.value.code == "approval_expired"
    assert ap.status == "expired"


def test_limit_gate_for_pre_authorized(session, project,
                                       fake_executors):
    from app.security import workflow as wfmod
    wfmod.set_autonomy_policy(
        session, project.id, level="pre_authorized",
        limits={"max_targets": 2}, actor="admin")
    session.commit()
    scope = _scope(session, project.id)
    w = _wf(session, project.id, scope_id=scope.id,
            steps=["discovery"],
            params={"discovery": {"targets": ["a.com", "b.com",
                                               "c.com"]}},
            autonomy_level="pre_authorized")
    res = _exec(session, w.id)
    assert res["status"] == "awaiting_approval"
    assert res["approval_type"] == "limit_increase"


# ── autonomy levels ────────────────────────────────────────────────────────


def test_unattended_requires_pre_authorized(session, project):
    from app.security import workflow as wfmod
    from app.core.errors import ConflictError
    with pytest.raises(ConflictError) as ei:
        wfmod.request_workflow(
            session, project.id, unattended=True, actor="scheduler")
        session.commit()
    assert ei.value.code == "autonomy_not_permitted"


def test_unattended_respects_allowed_steps(session, project):
    from app.security import workflow as wfmod
    from app.core.errors import ConflictError
    wfmod.set_autonomy_policy(
        session, project.id, level="pre_authorized",
        allowed_steps=["threat_sync"], actor="admin")
    session.commit()
    with pytest.raises(ConflictError) as ei:
        wfmod.request_workflow(
            session, project.id, steps=["discovery"],
            unattended=True, actor="scheduler")
        session.commit()
    assert ei.value.code == "steps_not_permitted"
    w = wfmod.request_workflow(
        session, project.id, steps=["threat_sync"],
        unattended=True, actor="scheduler")
    session.commit()
    assert w.autonomy_level == "pre_authorized"


def test_autonomy_policy_validation(session, project):
    from app.security import workflow as wfmod
    from app.core.errors import ConflictError
    with pytest.raises(ConflictError):
        wfmod.set_autonomy_policy(session, project.id, level="yolo",
                                  actor="t")
    with pytest.raises(ConflictError):
        wfmod.set_autonomy_policy(session, project.id,
                                  level="pre_authorized",
                                  limits={"max_targets": 99999},
                                  actor="t")
    with pytest.raises(ConflictError):
        wfmod.set_autonomy_policy(session, project.id,
                                  level="pre_authorized",
                                  allowed_steps=["not_a_step"],
                                  actor="t")


def test_suggest_next_operation(session, project):
    from app.security import workflow as wfmod
    res = wfmod.suggest_next_operation(session, project.id)
    assert res["autonomy_level"] == "manual"
    assert res["recommendation"]["operation"] == "workflow"
    assert "discovery" in res["recommendation"]["steps"]


def test_run_suggested_autonomous_gated(session, project):
    from app.security import workflow as wfmod
    # manual policy → no autonomous run
    assert wfmod.run_suggested_autonomous(
        session, project.id, actor="autonomy") is None
    # assisted → still no unattended run
    wfmod.set_autonomy_policy(session, project.id, level="assisted",
                              actor="t")
    session.commit()
    assert wfmod.run_suggested_autonomous(
        session, project.id, actor="autonomy") is None
    # pre_authorized → unattended workflow materializes
    wfmod.set_autonomy_policy(
        session, project.id, level="pre_authorized",
        allowed_steps=["discovery", "report"], actor="t")
    session.commit()
    w = wfmod.run_suggested_autonomous(session, project.id,
                                      actor="autonomy")
    assert w is not None
    session.commit()
    assert w.autonomy_level == "pre_authorized"
    assert "discovery" in w.steps_json


def test_run_suggested_autonomous_step_allowlist(session, project):
    from app.security import workflow as wfmod
    # suggestion wants discovery but policy only allows threat_sync →
    # request_workflow raises steps_not_permitted → returns None
    wfmod.set_autonomy_policy(
        session, project.id, level="pre_authorized",
        allowed_steps=["threat_sync"], actor="t")
    session.commit()
    assert wfmod.run_suggested_autonomous(
        session, project.id, actor="autonomy") is None


# ── reports ────────────────────────────────────────────────────────────────


def test_report_sections_and_classification(session, project):
    from app.security import report as rep
    r = rep.generate_report(session, project.id, actor="tester")
    session.commit()
    j = r.report_json
    for key in ("authorization", "assets", "methods", "findings",
                "risk", "remediation", "limitations", "timestamps"):
        assert key in j
    assert j["report_version"] == "sec-report-v1"
    assert j["findings"]["unknown"]["note"]
    md = rep.report_markdown(r)
    assert "Authorization" in md and "Limitations" in md


def test_report_scope_binding(session, project):
    from app.security import report as rep
    from app.core.errors import NotFoundError
    p2 = Project(name="s148c-" + uuid.uuid4().hex[:6],
                 slug="s148c-" + uuid.uuid4().hex[:6], owner="test")
    session.add(p2); session.commit()
    sc = _scope(session, p2.id)
    with pytest.raises(NotFoundError):
        rep.generate_report(session, project.id, scope_id=sc.id)
    r = rep.generate_report(session, project.id)
    session.commit()
    assert r.scope_id is None


# ── isolation ──────────────────────────────────────────────────────────────


def test_project_isolation(session, project):
    from app.security import workflow as wfmod
    from app.core.errors import NotFoundError
    p2 = Project(name="s148d-" + uuid.uuid4().hex[:6],
                 slug="s148d-" + uuid.uuid4().hex[:6], owner="test")
    session.add(p2); session.commit()
    w = _wf(session, project.id)
    with pytest.raises(NotFoundError):
        wfmod.get_workflow(session, p2.id, w.id)
    assert wfmod.list_workflows(session, p2.id) == []

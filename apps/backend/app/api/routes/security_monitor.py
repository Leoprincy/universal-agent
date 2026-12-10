"""Stage 14.7 API routes — security monitoring & incident intelligence.

Endpoints expose the monitoring overview/health, recurring schedules
(backed by ``job_schedules`` — no separate scheduler), manual runs,
the deduplicated security-event timeline with alert triage, and the
incident workspace with its append-only timeline.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import (
    AuthIdentity,
    get_current_identity,
    get_db_session,
    get_job_queue,
    get_project_service,
)
from app.core.errors import ConflictError, NotFoundError
from app.database.models import (
    JobSchedule,
    Project,
    SecurityAuthorizationScope,
    SecurityIncident,
    SecurityIncidentEvent,
    SecurityMonitorEvent,
    SecurityMonitorRun,
)
from app.schemas.job import JobCreate
from app.security import monitorintel as mi
from app.services.job import JobScheduleService, JobService
from app.services.project import ProjectService

router = APIRouter()


def _project(project_id_or_slug: str, identity: AuthIdentity,
             project_service: ProjectService) -> Project:
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    if not project:
        raise NotFoundError("Project not found")
    return project


def _run_resp(r: SecurityMonitorRun) -> dict[str, Any]:
    return {
        "id": r.id, "project_id": r.project_id, "status": r.status,
        "trigger": r.trigger, "schedule_name": r.schedule_name,
        "config": r.config_json, "stats": r.stats_json,
        "error": r.error, "requested_by": r.requested_by,
        "cancel_requested_at": (r.cancel_requested_at.isoformat()
                                if r.cancel_requested_at else None),
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "started_at": (r.started_at.isoformat()
                       if r.started_at else None),
        "finished_at": (r.finished_at.isoformat()
                        if r.finished_at else None),
    }


def _schedule_resp(s: JobSchedule) -> dict[str, Any]:
    return {
        "id": s.id, "project_id": s.project_id, "name": s.name,
        "job_type": s.job_type, "payload": s.payload_json,
        "interval_seconds": s.interval_seconds,
        "next_run_at": s.next_run_at.isoformat() if s.next_run_at else None,
        "last_run_at": s.last_run_at.isoformat() if s.last_run_at else None,
        "enabled": s.enabled,
        "created_by": s.created_by,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


def _event_resp(e: SecurityMonitorEvent) -> dict[str, Any]:
    return {
        "id": e.id, "project_id": e.project_id, "run_id": e.run_id,
        "event_type": e.event_type, "severity": e.severity,
        "title": e.title, "detail": e.detail, "asset_id": e.asset_id,
        "refs": e.refs_json, "dedup_key": e.dedup_key,
        "status": e.status, "occurrences": e.occurrences,
        "first_seen_at": e.first_seen_at.isoformat()
        if e.first_seen_at else None,
        "last_seen_at": e.last_seen_at.isoformat()
        if e.last_seen_at else None,
        "acknowledged_by": e.acknowledged_by,
        "acknowledged_at": e.acknowledged_at.isoformat()
        if e.acknowledged_at else None,
        "resolved_by": e.resolved_by,
        "resolved_at": e.resolved_at.isoformat()
        if e.resolved_at else None,
        "resolution_note": e.resolution_note,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }


def _incident_resp(i: SecurityIncident) -> dict[str, Any]:
    return {
        "id": i.id, "project_id": i.project_id, "title": i.title,
        "severity": i.severity, "status": i.status, "owner": i.owner,
        "summary": i.summary, "evidence": i.evidence_json,
        "related": i.related_json,
        "resolution_notes": i.resolution_notes,
        "resolved_by": i.resolved_by,
        "resolved_at": i.resolved_at.isoformat()
        if i.resolved_at else None,
        "closed_by": i.closed_by,
        "closed_at": i.closed_at.isoformat() if i.closed_at else None,
        "created_by": i.created_by,
        "created_at": i.created_at.isoformat() if i.created_at else None,
        "updated_at": i.updated_at.isoformat() if i.updated_at else None,
    }


def _incident_event_resp(e: SecurityIncidentEvent) -> dict[str, Any]:
    return {
        "id": e.id, "incident_id": e.incident_id, "kind": e.kind,
        "actor": e.actor, "detail": e.detail, "payload": e.payload_json,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }


def _get_run(session: Session, project_id: str,
             run_id: str) -> SecurityMonitorRun:
    r = session.get(SecurityMonitorRun, run_id)
    if r is None or r.project_id != project_id:
        raise NotFoundError("Monitor run not found")
    return r


def _get_event(session: Session, project_id: str,
               event_id: str) -> SecurityMonitorEvent:
    e = session.get(SecurityMonitorEvent, event_id)
    if e is None or e.project_id != project_id:
        raise NotFoundError("Monitor event not found")
    return e


def _get_incident(session: Session, project_id: str,
                  incident_id: str) -> SecurityIncident:
    i = session.get(SecurityIncident, incident_id)
    if i is None or i.project_id != project_id:
        raise NotFoundError("Incident not found")
    return i


def _get_schedule(session: Session, project_id: str,
                  schedule_id: str) -> JobSchedule:
    s = session.scalar(
        select(JobSchedule).where(
            JobSchedule.id == schedule_id,
            JobSchedule.project_id == project_id,
            JobSchedule.job_type == mi.JOB_TYPE))
    if s is None:
        raise NotFoundError("Monitor schedule not found")
    return s


# ── overview / health ─────────────────────────────────────────────────────


@router.get("/security/monitor/overview")
def monitor_overview(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    pid = project.id

    last_run = session.scalar(
        select(SecurityMonitorRun)
        .where(SecurityMonitorRun.project_id == pid)
        .order_by(SecurityMonitorRun.created_at.desc()).limit(1))
    active_schedules = session.scalar(
        select(func.count()).select_from(JobSchedule).where(
            JobSchedule.project_id == pid,
            JobSchedule.job_type == mi.JOB_TYPE,
            JobSchedule.enabled.is_(True))) or 0

    def _count(model, *conds) -> int:
        q = select(func.count()).select_from(model).where(
            model.project_id == pid, *conds)
        return session.scalar(q) or 0

    events_by_status = {
        st: _count(SecurityMonitorEvent,
                   SecurityMonitorEvent.status == st)
        for st in ("open", "acknowledged", "resolved")}
    events_by_severity = {
        sev: _count(SecurityMonitorEvent,
                    SecurityMonitorEvent.status.in_(
                        ("open", "acknowledged")),
                    SecurityMonitorEvent.severity == sev)
        for sev in ("critical", "high", "medium", "low", "info")}
    incidents_by_status = {
        st: _count(SecurityIncident,
                   SecurityIncident.status == st)
        for st in mi.INCIDENT_STATUSES}

    # per-dimension health from the latest run that has stats
    dim_health: dict[str, Any] = {}
    if last_run and last_run.stats_json:
        st = last_run.stats_json
        dim_health = {
            "version": st.get("version"),
            "baseline": st.get("baseline"),
            "dimensions_ok": st.get("dimensions_ok"),
            "dimensions_error": st.get("dimensions_error"),
            "entities": st.get("entities"),
            "changes": st.get("changes"),
            "changes_by_type": st.get("changes_by_type"),
        }

    return {
        "project_id": pid,
        "monitor_version": mi.MONITOR_VERSION,
        "last_run": _run_resp(last_run) if last_run else None,
        "active_schedules": active_schedules,
        "events": {"by_status": events_by_status,
                   "live_by_severity": events_by_severity},
        "incidents": {"by_status": incidents_by_status},
        "dimension_health": dim_health,
    }


# ── schedules ─────────────────────────────────────────────────────────────


class ScheduleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    interval_seconds: int = Field(default=3600, ge=300, le=604800)
    scope_id: Optional[str] = Field(default=None, max_length=36)
    dimensions: Optional[list[str]] = None
    asset_limit: Optional[int] = Field(default=None, ge=1, le=200)
    enabled: bool = True


@router.get("/security/monitor/schedules")
def list_schedules(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    rows = session.scalars(
        select(JobSchedule).where(
            JobSchedule.project_id == project.id,
            JobSchedule.job_type == mi.JOB_TYPE)
        .order_by(JobSchedule.name)).all()
    return {"items": [_schedule_resp(s) for s in rows],
            "total": len(rows)}


@router.post("/security/monitor/schedules",
             status_code=status.HTTP_201_CREATED)
def create_schedule(
    project_id_or_slug: str,
    body: ScheduleCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    dims = body.dimensions or list(mi.DEFAULT_DIMENSIONS)
    bad = [d for d in dims if d not in mi.DIMENSIONS]
    if bad:
        raise ConflictError(f"Unknown monitor dimensions: {bad}",
                            code="invalid_dimensions")
    if body.scope_id:
        scope = session.get(SecurityAuthorizationScope, body.scope_id)
        if scope is None or scope.project_id != project.id:
            raise NotFoundError("Authorization scope not found")
    payload = {
        "schedule_name": body.name.strip(),
        "scope_id": body.scope_id,
        "dimensions": dims,
        "asset_limit": body.asset_limit or mi.DEFAULT_ASSET_LIMIT,
    }
    sched = JobScheduleService(session).create_schedule(
        project.id, body.name.strip(), mi.JOB_TYPE, payload,
        body.interval_seconds,
        datetime.now(timezone.utc) + timedelta(seconds=body.interval_seconds),
        identity.owner)
    sched.enabled = body.enabled
    session.commit()
    session.refresh(sched)
    return _schedule_resp(sched)


@router.post("/security/monitor/schedules/{schedule_id}/pause")
def pause_schedule(
    project_id_or_slug: str, schedule_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    s = _get_schedule(session, project.id, schedule_id)
    s = JobScheduleService(session).set_enabled(
        s.id, project.id, False, identity.owner)
    return _schedule_resp(s)


@router.post("/security/monitor/schedules/{schedule_id}/resume")
def resume_schedule(
    project_id_or_slug: str, schedule_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    s = _get_schedule(session, project.id, schedule_id)
    s = JobScheduleService(session).set_enabled(
        s.id, project.id, True, identity.owner)
    return _schedule_resp(s)


# ── runs ──────────────────────────────────────────────────────────────────


class RunCreate(BaseModel):
    scope_id: Optional[str] = Field(default=None, max_length=36)
    dimensions: Optional[list[str]] = None
    asset_limit: Optional[int] = Field(default=None, ge=1, le=200)


@router.post("/security/monitor/runs",
             status_code=status.HTTP_201_CREATED)
def create_run(
    project_id_or_slug: str,
    body: Optional[RunCreate] = None,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = _project(project_id_or_slug, identity, project_service)
    config: dict[str, Any] = {}
    if body:
        if body.dimensions:
            bad = [d for d in body.dimensions if d not in mi.DIMENSIONS]
            if bad:
                raise ConflictError(
                    f"Unknown monitor dimensions: {bad}",
                    code="invalid_dimensions")
            config["dimensions"] = body.dimensions
        if body.scope_id:
            scope = session.get(SecurityAuthorizationScope,
                                body.scope_id)
            if scope is None or scope.project_id != project.id:
                raise NotFoundError("Authorization scope not found")
            config["scope_id"] = body.scope_id
        if body.asset_limit:
            config["asset_limit"] = body.asset_limit
    try:
        run = mi.request_monitor_run(
            session, project.id, config=config, trigger="manual",
            actor=identity.owner)
    except ConflictError:
        session.rollback()
        raise
    job = JobService(session, queue).create_job(
        JobCreate(job_type=mi.JOB_TYPE,
                  payload={"run_id": run.id}, max_attempts=2),
        project_id=project.id, actor=identity.owner)
    run.job_id = job.id
    session.commit()
    session.refresh(run)
    return _run_resp(run)


@router.get("/security/monitor/runs")
def list_runs(
    project_id_or_slug: str,
    run_status: Optional[str] = Query(default=None),
    trigger: Optional[str] = Query(default=None),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    q = select(SecurityMonitorRun).where(
        SecurityMonitorRun.project_id == project.id)
    if run_status:
        q = q.where(SecurityMonitorRun.status == run_status)
    if trigger:
        q = q.where(SecurityMonitorRun.trigger == trigger)
    rows = session.scalars(q.order_by(
        SecurityMonitorRun.created_at.desc()).limit(100)).all()
    return {"items": [_run_resp(r) for r in rows],
            "total": len(rows)}


@router.get("/security/monitor/runs/{run_id}")
def get_run(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _run_resp(_get_run(session, project.id, run_id))


@router.post("/security/monitor/runs/{run_id}/cancel")
def cancel_run(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    run = _get_run(session, project.id, run_id)
    mi.cancel_monitor_run(session, run, identity.owner)
    session.commit()
    session.refresh(run)
    return _run_resp(run)


# ── events / alerts ───────────────────────────────────────────────────────


class EventAction(BaseModel):
    action: str = Field(min_length=1, max_length=20)
    note: Optional[str] = Field(default=None, max_length=2000)


@router.get("/security/monitor/events")
def list_events(
    project_id_or_slug: str,
    event_type: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    event_status: Optional[str] = Query(default=None,
                                        alias="status"),
    asset_id: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    qy = select(SecurityMonitorEvent).where(
        SecurityMonitorEvent.project_id == project.id)
    if event_type:
        qy = qy.where(SecurityMonitorEvent.event_type == event_type)
    if severity:
        qy = qy.where(SecurityMonitorEvent.severity == severity)
    if event_status:
        qy = qy.where(SecurityMonitorEvent.status == event_status)
    if asset_id:
        qy = qy.where(SecurityMonitorEvent.asset_id == asset_id)
    if q:
        like = f"%{q}%"
        qy = qy.where(
            SecurityMonitorEvent.title.ilike(like)
            | SecurityMonitorEvent.detail.ilike(like))
    rows = session.scalars(qy.order_by(
        SecurityMonitorEvent.last_seen_at.desc()).limit(200)).all()
    return {"items": [_event_resp(e) for e in rows],
            "total": len(rows)}


@router.get("/security/monitor/events/{event_id}")
def get_event(
    project_id_or_slug: str, event_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _event_resp(_get_event(session, project.id, event_id))


@router.post("/security/monitor/events/{event_id}/status")
def event_status(
    project_id_or_slug: str, event_id: str, body: EventAction,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    e = _get_event(session, project.id, event_id)
    mi.set_event_status(session, e, body.action, identity.owner,
                        note=body.note)
    session.commit()
    session.refresh(e)
    return _event_resp(e)


# ── incidents ─────────────────────────────────────────────────────────────


class IncidentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    severity: str = Field(default="medium", max_length=12)
    owner: Optional[str] = Field(default=None, max_length=120)
    summary: Optional[str] = Field(default=None, max_length=5000)
    evidence: Optional[dict[str, Any]] = None
    related: Optional[dict[str, Any]] = None


class IncidentTransition(BaseModel):
    action: str = Field(min_length=1, max_length=20)
    note: Optional[str] = Field(default=None, max_length=5000)
    resolution_notes: Optional[str] = Field(default=None,
                                            max_length=5000)
    owner: Optional[str] = Field(default=None, max_length=120)


class IncidentNote(BaseModel):
    note: str = Field(min_length=1, max_length=5000)


class IncidentAssign(BaseModel):
    owner: str = Field(min_length=1, max_length=120)


class IncidentLink(BaseModel):
    related: dict[str, Any]


@router.get("/security/incidents")
def list_incidents(
    project_id_or_slug: str,
    inc_status: Optional[str] = Query(default=None, alias="status"),
    severity: Optional[str] = Query(default=None),
    owner: Optional[str] = Query(default=None),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    qy = select(SecurityIncident).where(
        SecurityIncident.project_id == project.id)
    if inc_status:
        qy = qy.where(SecurityIncident.status == inc_status)
    if severity:
        qy = qy.where(SecurityIncident.severity == severity)
    if owner:
        qy = qy.where(SecurityIncident.owner == owner)
    rows = session.scalars(qy.order_by(
        SecurityIncident.created_at.desc()).limit(200)).all()
    return {"items": [_incident_resp(i) for i in rows],
            "total": len(rows)}


@router.post("/security/incidents",
             status_code=status.HTTP_201_CREATED)
def create_incident(
    project_id_or_slug: str, body: IncidentCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    inc = mi.create_incident(
        session, project.id, title=body.title, severity=body.severity,
        owner=body.owner, summary=body.summary, evidence=body.evidence,
        related=body.related, actor=identity.owner)
    session.commit()
    session.refresh(inc)
    return _incident_resp(inc)


@router.get("/security/incidents/{incident_id}")
def get_incident(
    project_id_or_slug: str, incident_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    inc = _get_incident(session, project.id, incident_id)
    timeline = session.scalars(
        select(SecurityIncidentEvent).where(
            SecurityIncidentEvent.incident_id == inc.id)
        .order_by(SecurityIncidentEvent.created_at)).all()
    return {**_incident_resp(inc),
            "timeline": [_incident_event_resp(e) for e in timeline]}


@router.post("/security/incidents/{incident_id}/transition")
def transition_incident(
    project_id_or_slug: str, incident_id: str, body: IncidentTransition,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    inc = _get_incident(session, project.id, incident_id)
    mi.transition_incident(
        session, inc, body.action, identity.owner, note=body.note,
        resolution_notes=body.resolution_notes, owner=body.owner)
    session.commit()
    session.refresh(inc)
    return _incident_resp(inc)


@router.post("/security/incidents/{incident_id}/notes",
             status_code=status.HTTP_201_CREATED)
def add_incident_note(
    project_id_or_slug: str, incident_id: str, body: IncidentNote,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    inc = _get_incident(session, project.id, incident_id)
    ev = mi.add_incident_note(session, inc, identity.owner, body.note)
    session.commit()
    session.refresh(ev)
    return _incident_event_resp(ev)


@router.post("/security/incidents/{incident_id}/assign")
def assign_incident(
    project_id_or_slug: str, incident_id: str, body: IncidentAssign,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    inc = _get_incident(session, project.id, incident_id)
    mi.assign_incident(session, inc, body.owner, identity.owner)
    session.commit()
    session.refresh(inc)
    return _incident_resp(inc)


@router.post("/security/incidents/{incident_id}/links")
def link_incident(
    project_id_or_slug: str, incident_id: str, body: IncidentLink,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    inc = _get_incident(session, project.id, incident_id)
    mi.link_incident(session, inc, identity.owner, body.related)
    session.commit()
    session.refresh(inc)
    return _incident_resp(inc)

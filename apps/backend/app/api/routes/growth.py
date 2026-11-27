"""Stage 11 — Growth intelligence API."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import (AuthIdentity, get_current_identity,
    get_db_session, get_project_service)
from app.database.models import GrowthOpportunity, LearningRecord
from app.services.project import ProjectService
from app.api.routes.campaigns import _p
from app.intelligence import growth as g

router = APIRouter(prefix="/projects/{project_id_or_slug}",
                   tags=["growth-intelligence"])


@router.get("/growth/metrics")
def metrics(project_id_or_slug: str, days: int = Query(30, ge=1, le=365),
            identity: AuthIdentity = Depends(get_current_identity),
            ps: ProjectService = Depends(get_project_service),
            session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return g.growth_metrics(session, p.id, days)


@router.get("/growth/attribution")
def attribution(project_id_or_slug: str,
                identity: AuthIdentity = Depends(get_current_identity),
                ps: ProjectService = Depends(get_project_service),
                session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return g.attribute_outcomes(session, p.id)


@router.post("/growth/optimize")
def optimize(project_id_or_slug: str,
             identity: AuthIdentity = Depends(get_current_identity),
             ps: ProjectService = Depends(get_project_service),
             session: Session = Depends(get_db_session)):
    """Run one bounded optimization cycle (idempotent)."""
    p = _p(project_id_or_slug, identity, ps)
    return g.optimization_cycle(session, p.id)


@router.get("/growth/opportunities")
def opportunities(project_id_or_slug: str,
                  identity: AuthIdentity = Depends(get_current_identity),
                  ps: ProjectService = Depends(get_project_service),
                  session: Session = Depends(get_db_session)):
    from sqlalchemy import select
    p = _p(project_id_or_slug, identity, ps)
    rows = session.execute(select(GrowthOpportunity).where(
        GrowthOpportunity.project_id == p.id)).scalars().all()
    return {"items": [{"id": o.id, "title": o.title, "slug": o.slug,
                       "category": o.category,
                       "confidence": float(o.confidence_score) if o.confidence_score else None,
                       "status": o.status} for o in rows],
            "total": len(rows)}


@router.get("/growth/recommendations")
def recommendations(project_id_or_slug: str,
                    identity: AuthIdentity = Depends(get_current_identity),
                    ps: ProjectService = Depends(get_project_service),
                    session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    return {"items": g.generate_recommendations(session, p.id)}


@router.get("/growth/experiments/{eid}/evaluate")
def evaluate_exp(project_id_or_slug: str, eid: str,
                 identity: AuthIdentity = Depends(get_current_identity),
                 ps: ProjectService = Depends(get_project_service),
                 session: Session = Depends(get_db_session)):
    p = _p(project_id_or_slug, identity, ps)
    res = g.evaluate_experiment(session, p.id, eid)
    if res is None:
        raise HTTPException(404, "experiment not found")
    return res


@router.post("/growth/schedule")
def schedule_optimization(project_id_or_slug: str,
                          interval_hours: int = 24,
                          identity: AuthIdentity = Depends(get_current_identity),
                          ps: ProjectService = Depends(get_project_service),
                          session: Session = Depends(get_db_session)):
    """Create/enable a recurring growth.optimize schedule (idempotent)."""
    from datetime import datetime, timedelta, timezone
    from app.database.models import JobSchedule
    from sqlalchemy import select
    p = _p(project_id_or_slug, identity, ps)
    existing = session.execute(select(JobSchedule).where(
        JobSchedule.project_id == p.id,
        JobSchedule.job_type == "growth.optimize")).scalar_one_or_none()
    if existing:
        existing.enabled = True
        existing.interval_seconds = interval_hours * 3600
        session.commit()
        return {"id": existing.id, "enabled": True,
                "interval_hours": interval_hours, "existing": True}
    import uuid
    s = JobSchedule(
        id=str(uuid.uuid4()), project_id=p.id,
        name="growth-optimization", job_type="growth.optimize",
        payload_json={"project_id": p.id},
        created_by=identity.owner,
        interval_seconds=interval_hours * 3600,
        next_run_at=datetime.now(timezone.utc) +
            timedelta(hours=interval_hours), enabled=True)
    session.add(s); session.commit()
    return {"id": s.id, "enabled": True,
            "interval_hours": interval_hours, "existing": False}


@router.get("/growth/schedule")
def get_schedule(project_id_or_slug: str,
                 identity: AuthIdentity = Depends(get_current_identity),
                 ps: ProjectService = Depends(get_project_service),
                 session: Session = Depends(get_db_session)):
    from app.database.models import JobSchedule
    from sqlalchemy import select
    p = _p(project_id_or_slug, identity, ps)
    rows = session.execute(select(JobSchedule).where(
        JobSchedule.project_id == p.id,
        JobSchedule.job_type == "growth.optimize")).scalars().all()
    return {"items": [{"id": s.id, "enabled": s.enabled,
                       "interval_hours": s.interval_seconds // 3600,
                       "next_run_at": s.next_run_at.isoformat() if s.next_run_at else None}
                      for s in rows]}

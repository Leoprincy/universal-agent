"""Stage 8 prospecting services: profiles, prospects, discovery runs."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timezone
from typing import Any, Optional, Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.database.models import (
    Job,
    Prospect,
    ProspectDiscoveryRun,
    ProspectEvidence,
    Project,
    TargetProfile,
)
from app.jobs.queue import JobQueue
from app.schemas.job import JobCreate
from app.schemas.prospecting import (
    DiscoveryRunCreate,
    ProspectReviewUpdate,
    TargetProfileCreate,
    TargetProfileUpdate,
)
from app.services.job import JobService


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TargetProfileService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _get(self, profile_id: str, project_id: str) -> TargetProfile:
        p = self._session.scalar(
            select(TargetProfile).where(
                (TargetProfile.id == profile_id)
                & (TargetProfile.project_id == project_id)))
        if not p:
            raise NotFoundError(
                f"Target profile '{profile_id}' not found in this project")
        return p

    def list_profiles(self, project_id: str) -> Sequence[TargetProfile]:
        return self._session.scalars(
            select(TargetProfile)
            .where(TargetProfile.project_id == project_id)
            .order_by(TargetProfile.created_at.desc())).all()

    def get_profile(self, profile_id: str, project_id: str) -> TargetProfile:
        return self._get(profile_id, project_id)

    def create_profile(self, data: TargetProfileCreate,
                       project_id: str) -> TargetProfile:
        p = TargetProfile(
            id=str(uuid.uuid4()), project_id=project_id,
            name=data.name.strip(), description=data.description,
            target_type=data.target_type.strip() or "organization",
            industries=list(data.industries),
            target_audience=data.target_audience,
            org_sizes=list(data.org_sizes), geography=data.geography,
            locations=list(data.locations),
            products_services=data.products_services,
            business_needs=data.business_needs,
            desired_characteristics=list(data.desired_characteristics),
            excluded_industries=list(data.excluded_industries),
            excluded_types=list(data.excluded_types),
            qualification_criteria=dict(data.qualification_criteria),
            keywords=list(data.keywords),
            search_constraints=data.search_constraints,
            min_qualification_score=data.min_qualification_score,
            is_active=data.is_active)
        self._session.add(p)
        self._session.commit()
        self._session.refresh(p)
        return p

    def update_profile(self, profile_id: str, data: TargetProfileUpdate,
                       project_id: str) -> TargetProfile:
        p = self._get(profile_id, project_id)
        for field, value in data.model_dump(
                exclude_unset=True).items():
            if field in ("industries", "org_sizes", "locations",
                         "desired_characteristics", "excluded_industries",
                         "excluded_types", "keywords") and value is not None:
                value = list(value)
            if field == "qualification_criteria" and value is not None:
                value = dict(value)
            if field == "name" and isinstance(value, str):
                value = value.strip()
            setattr(p, field, value)
        p.updated_at = _utcnow()
        self._session.commit()
        self._session.refresh(p)
        return p

    def set_active(self, profile_id: str, active: bool,
                   project_id: str) -> TargetProfile:
        return self.update_profile(
            profile_id, TargetProfileUpdate(is_active=active), project_id)

    def delete_profile(self, profile_id: str, project_id: str) -> None:
        p = self._get(profile_id, project_id)
        # Prospects keep their data; target_profile_id becomes NULL.
        self._session.delete(p)
        self._session.commit()


class ProspectService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _get(self, prospect_id: str, project_id: str) -> Prospect:
        p = self._session.scalar(
            select(Prospect).where(
                (Prospect.id == prospect_id)
                & (Prospect.project_id == project_id)))
        if not p:
            raise NotFoundError(
                f"Prospect '{prospect_id}' not found in this project")
        return p

    def list_prospects(
        self, project_id: str, *,
        target_profile_id: str | None = None,
        prospect_type: str | None = None,
        industry: str | None = None,
        geography: str | None = None,
        qualification_status: str | None = None,
        verification_status: str | None = None,
        q: str | None = None,
        sort: str = "score",
        limit: int = 50, offset: int = 0,
    ) -> tuple[Sequence[Prospect], int]:
        base = select(Prospect).where(Prospect.project_id == project_id)
        count_q = (select(func.count()).select_from(Prospect)
                   .where(Prospect.project_id == project_id))
        conds = []
        if target_profile_id:
            conds.append(Prospect.target_profile_id == target_profile_id)
        if prospect_type:
            conds.append(Prospect.prospect_type == prospect_type)
        if industry:
            conds.append(func.lower(Prospect.industry).contains(
                industry.lower()))
        if geography:
            conds.append(func.lower(Prospect.geography).contains(
                geography.lower()))
        if qualification_status:
            conds.append(
                Prospect.qualification_status == qualification_status)
        if verification_status:
            conds.append(
                Prospect.verification_status == verification_status)
        if q:
            like = f"%{q.strip()}%"
            conds.append(or_(
                Prospect.name.ilike(like),
                Prospect.normalized_domain.ilike(like),
                Prospect.description.ilike(like)))
        for c in conds:
            base = base.where(c)
            count_q = count_q.where(c)
        total = self._session.scalar(count_q) or 0
        order = {
            "score": Prospect.qualification_score.desc(),
            "name": Prospect.name.asc(),
            "discovered": Prospect.last_discovered_at.desc(),
            "verified": Prospect.last_verified_at.desc(),
        }.get(sort, Prospect.qualification_score.desc())
        items = self._session.scalars(
            base.order_by(order, Prospect.id)
            .offset(offset).limit(limit)).all()
        return items, total

    def get_prospect(self, prospect_id: str,
                     project_id: str) -> Prospect:
        return self._get(prospect_id, project_id)

    def list_evidence(self, prospect_id: str,
                      project_id: str) -> Sequence[ProspectEvidence]:
        self._get(prospect_id, project_id)
        return self._session.scalars(
            select(ProspectEvidence)
            .where(ProspectEvidence.prospect_id == prospect_id)
            .order_by(ProspectEvidence.created_at)).all()

    def review_prospect(self, prospect_id: str, data: ProspectReviewUpdate,
                        project_id: str) -> Prospect:
        p = self._get(prospect_id, project_id)
        if data.qualification_status is not None:
            p.qualification_status = data.qualification_status
        if data.verification_status is not None:
            p.verification_status = data.verification_status
            if data.verification_status == "verified":
                p.last_verified_at = _utcnow()
        if data.review_notes is not None:
            p.review_notes = data.review_notes
        meta = dict(p.metadata_json or {})
        if data.tags is not None:
            meta["tags"] = list(data.tags)
        p.metadata_json = meta
        p.updated_at = _utcnow()
        self._session.commit()
        self._session.refresh(p)
        return p

    def rescore_prospect(self, prospect_id: str, score: float,
                         breakdown: dict[str, Any],
                         project_id: str) -> Prospect:
        p = self._get(prospect_id, project_id)
        p.qualification_score = score
        meta = dict(p.metadata_json or {})
        meta["ranking"] = breakdown
        p.metadata_json = meta
        p.updated_at = _utcnow()
        self._session.commit()
        self._session.refresh(p)
        return p

    def export_csv(self, project_id: str) -> str:
        items, _ = self.list_prospects(project_id, limit=10000)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow([
            "name", "type", "industry", "geography", "location",
            "website", "score", "qualification_status",
            "verification_status", "discovery_source",
            "first_discovered_at", "last_verified_at", "review_notes",
        ])
        for p in items:
            w.writerow([
                p.name, p.prospect_type, p.industry or "",
                p.geography or "", p.location or "", p.website or "",
                p.qualification_score if p.qualification_score is not None
                else "", p.qualification_status, p.verification_status,
                p.discovery_source or "",
                p.first_discovered_at.isoformat()
                if p.first_discovered_at else "",
                p.last_verified_at.isoformat()
                if p.last_verified_at else "",
                (p.review_notes or "").replace("\n", " ")[:500],
            ])
        return buf.getvalue()


class DiscoveryService:
    """Creates and tracks prospect discovery runs via the job system."""

    def __init__(self, session: Session, queue: JobQueue | None = None) -> None:
        self._session = session
        self._queue = queue

    def _get_run(self, run_id: str, project_id: str) -> ProspectDiscoveryRun:
        r = self._session.scalar(
            select(ProspectDiscoveryRun).where(
                (ProspectDiscoveryRun.id == run_id)
                & (ProspectDiscoveryRun.project_id == project_id)))
        if not r:
            raise NotFoundError(
                f"Discovery run '{run_id}' not found in this project")
        return r

    async def create_run(self, project_id: str, data: DiscoveryRunCreate,
                   actor: str) -> ProspectDiscoveryRun:
        profile = self._session.scalar(
            select(TargetProfile).where(
                (TargetProfile.id == data.target_profile_id)
                & (TargetProfile.project_id == project_id)))
        if not profile:
            raise NotFoundError(
                "Target profile not found in this project")
        if not profile.is_active:
            raise ConflictError(
                "Target profile is inactive", code="profile_inactive")
        run = ProspectDiscoveryRun(
            id=str(uuid.uuid4()), project_id=project_id,
            target_profile_id=profile.id, status="pending",
            parameters_json=data.model_dump(), created_by=actor)
        self._session.add(run)
        self._session.flush()
        job = JobService(self._session, self._queue).create_job(
            JobCreate(
                job_type="prospecting.run",
                payload={"run_id": run.id},
                max_attempts=2,
            ),
            project_id=project_id, actor=actor)
        run.job_id = job.id
        # Enqueue the job so it can be processed by workers
        job = await JobService(self._session, self._queue).enqueue_job(
            job.id, project_id, actor
        )
        self._session.commit()
        self._session.refresh(run)
        return run

    def list_runs(self, project_id: str, limit: int = 50,
                  offset: int = 0) -> tuple[Sequence[ProspectDiscoveryRun], int]:
        total = self._session.scalar(
            select(func.count()).select_from(ProspectDiscoveryRun).where(
                ProspectDiscoveryRun.project_id == project_id)) or 0
        items = self._session.scalars(
            select(ProspectDiscoveryRun)
            .where(ProspectDiscoveryRun.project_id == project_id)
            .order_by(ProspectDiscoveryRun.created_at.desc())
            .offset(offset).limit(limit)).all()
        return items, total

    def get_run(self, run_id: str, project_id: str) -> ProspectDiscoveryRun:
        return self._get_run(run_id, project_id)

    def cancel_run(self, run_id: str, project_id: str,
                   actor: str) -> ProspectDiscoveryRun:
        run = self._get_run(run_id, project_id)
        if run.status in ("completed", "failed", "cancelled",
                          "partially_completed"):
            raise ConflictError(
                f"Run already {run.status}", code="run_terminal")
        run.status = "cancelled"
        run.finished_at = _utcnow()
        if run.job_id:
            job = self._session.scalar(
                select(Job).where(Job.id == run.job_id))
            if job is not None and job.status in ("pending", "queued",
                                                  "running"):
                job.cancel_requested_at = _utcnow()
                job.cancel_requested_by = actor
        self._session.commit()
        self._session.refresh(run)
        return run

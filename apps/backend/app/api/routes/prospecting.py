"""Stage 8 prospecting API routes."""

from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import PlainTextResponse

from app.api.dependencies import (
    AuthIdentity,
    get_current_identity,
    get_db_session,
    get_job_queue,
    get_project_service,
)
from app.schemas.job import JobCreate
from app.schemas.prospecting import (
    DiscoveryRunCreate,
    DiscoveryRunListResponse,
    DiscoveryRunResponse,
    MapsScrapeCreate,
    MapsScrapeResponse,
    ProspectDetailResponse,
    ProspectEvidenceResponse,
    ProspectListResponse,
    ProspectResponse,
    ProspectReviewUpdate,
    TargetProfileCreate,
    TargetProfileListResponse,
    TargetProfileResponse,
    TargetProfileUpdate,
)
from app.services.job import JobService
from app.services.project import ProjectService
from app.services.prospecting import (
    DiscoveryService,
    ProspectService,
    TargetProfileService,
)
from sqlalchemy.orm import Session

router = APIRouter()


def _profile_resp(p) -> TargetProfileResponse:
    return TargetProfileResponse(
        id=p.id, project_id=p.project_id, name=p.name,
        description=p.description, target_type=p.target_type,
        industries=p.industries or [], target_audience=p.target_audience,
        org_sizes=p.org_sizes or [], geography=p.geography,
        locations=p.locations or [],
        products_services=p.products_services,
        business_needs=p.business_needs,
        desired_characteristics=p.desired_characteristics or [],
        excluded_industries=p.excluded_industries or [],
        excluded_types=p.excluded_types or [],
        qualification_criteria=p.qualification_criteria or {},
        keywords=p.keywords or [],
        search_constraints=p.search_constraints,
        min_qualification_score=float(p.min_qualification_score or 0),
        is_active=p.is_active,
        created_at=p.created_at, updated_at=p.updated_at)


def _run_resp(r) -> DiscoveryRunResponse:
    return DiscoveryRunResponse(
        id=r.id, project_id=r.project_id,
        target_profile_id=r.target_profile_id, job_id=r.job_id,
        status=r.status, parameters_json=r.parameters_json,
        stats_json=r.stats_json, error=r.error, created_by=r.created_by,
        created_at=r.created_at, started_at=r.started_at,
        finished_at=r.finished_at)


def _prospect_resp(p) -> ProspectResponse:
    return ProspectResponse(
        id=p.id, project_id=p.project_id,
        target_profile_id=p.target_profile_id, name=p.name,
        normalized_name=p.normalized_name, prospect_type=p.prospect_type,
        website=p.website, normalized_domain=p.normalized_domain,
        description=p.description, industry=p.industry,
        geography=p.geography, location=p.location,
        qualification_score=(float(p.qualification_score)
                             if p.qualification_score is not None else None),
        qualification_status=p.qualification_status,
        verification_status=p.verification_status,
        discovery_source=p.discovery_source,
        first_discovered_at=p.first_discovered_at,
        last_discovered_at=p.last_discovered_at,
        last_verified_at=p.last_verified_at,
        review_notes=p.review_notes, metadata=p.metadata_json,
        created_at=p.created_at, updated_at=p.updated_at)


def _evidence_resp(e) -> ProspectEvidenceResponse:
    return ProspectEvidenceResponse(
        id=e.id, prospect_id=e.prospect_id, project_id=e.project_id,
        source_url=e.source_url, source_title=e.source_title,
        source_provider=e.source_provider, evidence_type=e.evidence_type,
        evidence_text=e.evidence_text,
        evidence_timestamp=e.evidence_timestamp, fetched_at=e.fetched_at,
        verification_status=e.verification_status,
        metadata=e.metadata_json, created_at=e.created_at)


# ── target profiles ──────────────────────────────────────────────────────

@router.get("/profiles", response_model=TargetProfileListResponse)
def list_profiles(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    items = TargetProfileService(session).list_profiles(project.id)
    return TargetProfileListResponse(
        items=[_profile_resp(p) for p in items], total=len(items))


@router.post("/profiles", response_model=TargetProfileResponse,
             status_code=status.HTTP_201_CREATED)
def create_profile(
    project_id_or_slug: str, data: TargetProfileCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    p = TargetProfileService(session).create_profile(data, project.id)
    return _profile_resp(p)


@router.get("/profiles/{profile_id}", response_model=TargetProfileResponse)
def get_profile(
    project_id_or_slug: str, profile_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    p = TargetProfileService(session).get_profile(profile_id, project.id)
    return _profile_resp(p)


@router.patch("/profiles/{profile_id}", response_model=TargetProfileResponse)
def update_profile(
    project_id_or_slug: str, profile_id: str, data: TargetProfileUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    p = TargetProfileService(session).update_profile(
        profile_id, data, project.id)
    return _profile_resp(p)


@router.post("/profiles/{profile_id}/activate",
             response_model=TargetProfileResponse)
def activate_profile(
    project_id_or_slug: str, profile_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    p = TargetProfileService(session).set_active(
        profile_id, True, project.id)
    return _profile_resp(p)


@router.post("/profiles/{profile_id}/deactivate",
             response_model=TargetProfileResponse)
def deactivate_profile(
    project_id_or_slug: str, profile_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    p = TargetProfileService(session).set_active(
        profile_id, False, project.id)
    return _profile_resp(p)


@router.delete("/profiles/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_profile(
    project_id_or_slug: str, profile_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    TargetProfileService(session).delete_profile(profile_id, project.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── discovery runs ───────────────────────────────────────────────────────

@router.post("/discovery-runs", response_model=DiscoveryRunResponse,
             status_code=status.HTTP_201_CREATED)
async def create_discovery_run(
    project_id_or_slug: str, data: DiscoveryRunCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    svc = DiscoveryService(session, queue=queue)
    run = await svc.create_run(project.id, data, actor=identity.owner)
    return _run_resp(run)


@router.get("/discovery-runs", response_model=DiscoveryRunListResponse)
def list_discovery_runs(
    project_id_or_slug: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    items, total = DiscoveryService(session).list_runs(
        project.id, limit=limit, offset=offset)
    return DiscoveryRunListResponse(
        items=[_run_resp(r) for r in items], total=total,
        limit=limit, offset=offset)


@router.get("/discovery-runs/{run_id}", response_model=DiscoveryRunResponse)
def get_discovery_run(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    run = DiscoveryService(session).get_run(run_id, project.id)
    return _run_resp(run)


@router.post("/discovery-runs/{run_id}/cancel",
             response_model=DiscoveryRunResponse)
def cancel_discovery_run(
    project_id_or_slug: str, run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    run = DiscoveryService(session).cancel_run(
        run_id, project.id, actor=identity.owner)
    return _run_resp(run)


# ── google maps scrape ───────────────────────────────────────────────────

@router.post("/maps-scrape", response_model=MapsScrapeResponse,
             status_code=status.HTTP_202_ACCEPTED)
async def create_maps_scrape(
    project_id_or_slug: str, data: MapsScrapeCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
    queue=Depends(get_job_queue),
):
    """Queue a Google Maps scrape → prospects import job.

    Requires the external scraper tool (docker image or binary) to be
    reachable from the worker — see UGA_MAPS_SCRAPER_* settings.
    """
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    svc = JobService(session, queue=queue)
    job = svc.create_job(
        JobCreate(
            job_type="prospecting.maps_scrape",
            payload=data.model_dump(),
            max_attempts=1,
        ),
        project_id=project.id, actor=identity.owner)
    job = await svc.enqueue_job(job.id, project.id, identity.owner)
    session.commit()
    return MapsScrapeResponse(job_id=job.id, status=job.status)


# ── prospects ────────────────────────────────────────────────────────────

@router.get("/prospects", response_model=ProspectListResponse)
def list_prospects(
    project_id_or_slug: str,
    target_profile_id: str | None = Query(None),
    prospect_type: str | None = Query(None),
    industry: str | None = Query(None),
    geography: str | None = Query(None),
    qualification_status: str | None = Query(None),
    verification_status: str | None = Query(None),
    q: str | None = Query(None),
    sort: str = Query("score"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    items, total = ProspectService(session).list_prospects(
        project.id, target_profile_id=target_profile_id,
        prospect_type=prospect_type, industry=industry,
        geography=geography,
        qualification_status=qualification_status,
        verification_status=verification_status, q=q, sort=sort,
        limit=limit, offset=offset)
    return ProspectListResponse(
        items=[_prospect_resp(p) for p in items], total=total,
        limit=limit, offset=offset)


@router.get("/prospects/export.csv")
def export_prospects_csv(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    csv_text = ProspectService(session).export_csv(project.id)
    return PlainTextResponse(
        csv_text, media_type="text/csv",
        headers={"Content-Disposition":
                 f'attachment; filename="prospects-{project.slug}.csv"'})


@router.get("/prospects/{prospect_id}",
            response_model=ProspectDetailResponse)
def get_prospect(
    project_id_or_slug: str, prospect_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    svc = ProspectService(session)
    p = svc.get_prospect(prospect_id, project.id)
    ev = svc.list_evidence(prospect_id, project.id)
    base = _prospect_resp(p)
    return ProspectDetailResponse(
        **base.model_dump(),
        evidence=[_evidence_resp(e) for e in ev])


@router.patch("/prospects/{prospect_id}", response_model=ProspectResponse)
def review_prospect(
    project_id_or_slug: str, prospect_id: str, data: ProspectReviewUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner)
    p = ProspectService(session).review_prospect(
        prospect_id, data, project.id)
    return _prospect_resp(p)

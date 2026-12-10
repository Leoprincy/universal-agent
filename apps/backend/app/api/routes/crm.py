"""Stage 9 CRM routes — orgs, contacts, lifecycle, interactions,
follow-ups, drafts, conversions, relationship intelligence."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import (
    AuthIdentity, get_current_identity, get_db_session,
    get_project_service,
)
from app.schemas.crm import (
    ContactCreate, ContactOut, ContactUpdate, ConversionCreate,
    ConversionOut, CrmStats, DraftCreate, DraftOut, DraftUpdate,
    FollowupCreate, FollowupOut, FollowupUpdate, GenerateFollowupsRequest,
    InteractionCreate, InteractionOut, LifecycleHistoryOut,
    LifecycleTransition, OrgCreate, OrgOut, OrgUpdate,
    RelationshipSummary,
)
from app.services import crm as crm_service
from app.services.project import ProjectService

router = APIRouter()


def _project(project_id_or_slug: str, identity: AuthIdentity,
             project_service: ProjectService):
    return project_service.get_project(
        project_id_or_slug, owner=identity.owner)


# ── Organizations ─────────────────────────────────────────────────────────

@router.get("/organizations", response_model=dict)
def list_orgs(
    project_id_or_slug: str,
    q: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items, total = crm_service.list_orgs(
        session, project.id, q=q, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit,
            "offset": offset}


@router.post("/organizations", response_model=OrgOut,
             status_code=status.HTTP_201_CREATED)
def create_org(
    project_id_or_slug: str, payload: OrgCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    org = crm_service.create_org(
        session, project.id, payload.model_dump())
    return OrgOut.model_validate(org)


@router.get("/organizations/{org_id}", response_model=OrgOut)
def get_org(
    project_id_or_slug: str, org_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    org = crm_service.get_org(session, project.id, org_id)
    if not org:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return OrgOut.model_validate(org)


@router.patch("/organizations/{org_id}", response_model=OrgOut)
def update_org(
    project_id_or_slug: str, org_id: str, payload: OrgUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    org = crm_service.update_org(
        session, project.id, org_id,
        payload.model_dump(exclude_unset=True))
    if not org:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return OrgOut.model_validate(org)


@router.delete("/organizations/{org_id}",
               status_code=status.HTTP_204_NO_CONTENT)
def delete_org(
    project_id_or_slug: str, org_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    if not crm_service.delete_org(session, project.id, org_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")


# ── Contacts ──────────────────────────────────────────────────────────────

@router.get("/contacts", response_model=dict)
def list_contacts(
    project_id_or_slug: str,
    org_id: Optional[str] = Query(default=None),
    prospect_id: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items, total = crm_service.list_contacts(
        session, project.id, org_id=org_id, prospect_id=prospect_id,
        q=q, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit,
            "offset": offset}


@router.post("/contacts", response_model=ContactOut,
             status_code=status.HTTP_201_CREATED)
def create_contact(
    project_id_or_slug: str, payload: ContactCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    c = crm_service.create_contact(
        session, project.id, payload.model_dump())
    return ContactOut.model_validate(c)


@router.get("/contacts/{contact_id}", response_model=ContactOut)
def get_contact(
    project_id_or_slug: str, contact_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    c = crm_service.get_contact(session, project.id, contact_id)
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return ContactOut.model_validate(c)


@router.patch("/contacts/{contact_id}", response_model=ContactOut)
def update_contact(
    project_id_or_slug: str, contact_id: str, payload: ContactUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    c = crm_service.update_contact(
        session, project.id, contact_id,
        payload.model_dump(exclude_unset=True))
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return ContactOut.model_validate(c)


@router.delete("/contacts/{contact_id}",
               status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(
    project_id_or_slug: str, contact_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    if not crm_service.delete_contact(session, project.id, contact_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")


# ── Lifecycle ─────────────────────────────────────────────────────────────

@router.post("/prospects/{prospect_id}/lifecycle", response_model=dict)
def transition_lifecycle(
    project_id_or_slug: str, prospect_id: str,
    payload: LifecycleTransition,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    p, err = crm_service.transition_lifecycle(
        session, project.id, prospect_id, payload.to_status,
        reason=payload.reason, actor=payload.actor)
    if err == "not_found":
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            "Prospect not found")
    if err:
        raise HTTPException(status.HTTP_409_CONFLICT, err)
    return {"prospect_id": p.id, "lifecycle_status": p.lifecycle_status}


@router.get("/prospects/{prospect_id}/lifecycle/history",
            response_model=list[LifecycleHistoryOut])
def lifecycle_history(
    project_id_or_slug: str, prospect_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return crm_service.lifecycle_history(session, project.id, prospect_id)


# ── Interactions ──────────────────────────────────────────────────────────

@router.get("/interactions", response_model=dict)
def list_interactions(
    project_id_or_slug: str,
    prospect_id: Optional[str] = Query(default=None),
    org_id: Optional[str] = Query(default=None),
    contact_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items, total = crm_service.list_interactions(
        session, project.id, prospect_id=prospect_id, org_id=org_id,
        contact_id=contact_id, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit,
            "offset": offset}


@router.post("/interactions", response_model=InteractionOut,
             status_code=status.HTTP_201_CREATED)
def create_interaction(
    project_id_or_slug: str, payload: InteractionCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    ix = crm_service.create_interaction(
        session, project.id, payload.model_dump())
    return InteractionOut.model_validate(ix)


@router.get("/interactions/{ix_id}", response_model=InteractionOut)
def get_interaction(
    project_id_or_slug: str, ix_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    ix = crm_service.get_interaction(session, project.id, ix_id)
    if not ix:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return InteractionOut.model_validate(ix)


@router.delete("/interactions/{ix_id}",
               status_code=status.HTTP_204_NO_CONTENT)
def delete_interaction(
    project_id_or_slug: str, ix_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    if not crm_service.delete_interaction(session, project.id, ix_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")


# ── Follow-ups ────────────────────────────────────────────────────────────

@router.get("/followups", response_model=dict)
def list_followups(
    project_id_or_slug: str,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    prospect_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items, total = crm_service.list_followups(
        session, project.id, status=status_filter,
        prospect_id=prospect_id, limit=limit, offset=offset)
    return {"items": [FollowupOut.model_validate(f).model_dump()
                      for f in items],
            "total": total, "limit": limit, "offset": offset}


@router.post("/followups", response_model=FollowupOut,
             status_code=status.HTTP_201_CREATED)
def create_followup(
    project_id_or_slug: str, payload: FollowupCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    f = crm_service.create_followup(
        session, project.id, payload.model_dump())
    return FollowupOut.model_validate(f)


@router.post("/followups/generate", response_model=dict)
def generate_followups(
    project_id_or_slug: str, payload: GenerateFollowupsRequest,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return crm_service.generate_followups(
        session, project.id, prospect_id=payload.prospect_id,
        max_per_prospect=payload.max_per_prospect)


@router.patch("/followups/{fid}", response_model=FollowupOut)
def update_followup(
    project_id_or_slug: str, fid: str, payload: FollowupUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    f = crm_service.update_followup(
        session, project.id, fid,
        payload.model_dump(exclude_unset=True))
    if not f:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return FollowupOut.model_validate(f)


# ── Outreach drafts ───────────────────────────────────────────────────────

@router.get("/drafts", response_model=dict)
def list_drafts(
    project_id_or_slug: str,
    prospect_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items, total = crm_service.list_drafts(
        session, project.id, prospect_id=prospect_id,
        limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit,
            "offset": offset}


@router.post("/drafts", response_model=DraftOut,
             status_code=status.HTTP_201_CREATED)
def create_draft(
    project_id_or_slug: str, payload: DraftCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    d = crm_service.create_draft(
        session, project.id, payload.model_dump())
    return DraftOut.model_validate(d)


@router.post("/drafts/generate/{prospect_id}", response_model=DraftOut,
             status_code=status.HTTP_201_CREATED)
def generate_draft(
    project_id_or_slug: str, prospect_id: str,
    draft_type: str = Query(default="intro"),
    contact_id: Optional[str] = Query(default=None),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    try:
        d = crm_service.generate_draft(
            session, project.id, prospect_id=prospect_id,
            draft_type=draft_type, contact_id=contact_id, project=project)
    except ValueError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e))
    return DraftOut.model_validate(d)


@router.get("/drafts/{did}", response_model=DraftOut)
def get_draft(
    project_id_or_slug: str, did: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    d = crm_service.get_draft(session, project.id, did)
    if not d:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return DraftOut.model_validate(d)


@router.patch("/drafts/{did}", response_model=DraftOut)
def update_draft(
    project_id_or_slug: str, did: str, payload: DraftUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    d = crm_service.update_draft(
        session, project.id, did,
        payload.model_dump(exclude_unset=True))
    if not d:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return DraftOut.model_validate(d)


# ── Conversions / losses ──────────────────────────────────────────────────

@router.get("/conversions", response_model=dict)
def list_conversions(
    project_id_or_slug: str,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    items, total = crm_service.list_conversions(
        session, project.id, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit,
            "offset": offset}


@router.post("/conversions", response_model=ConversionOut,
             status_code=status.HTTP_201_CREATED)
def create_conversion(
    project_id_or_slug: str, payload: ConversionCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    try:
        cv = crm_service.create_conversion(
            session, project.id, payload.model_dump())
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))
    return ConversionOut.model_validate(cv)


# ── Relationship intelligence & stats ─────────────────────────────────────

@router.get("/prospects/{prospect_id}/relationship",
            response_model=RelationshipSummary)
def relationship_summary(
    project_id_or_slug: str, prospect_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    s = crm_service.relationship_summary(session, project.id, prospect_id)
    if not s:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return RelationshipSummary.model_validate(s)


@router.get("/stats", response_model=CrmStats)
def crm_stats(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return crm_service.crm_stats(session, project.id)

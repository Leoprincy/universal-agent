"""Stage 9 CRM service — orgs, contacts, lifecycle, interactions,
follow-ups, drafts, conversions. All project-scoped, deterministic."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import (
    CrmContact, CrmConversion, CrmFollowup, CrmInteraction,
    CrmLifecycleHistory, CrmOrganization, CrmOutreachDraft, Prospect,
)
from app.schemas.crm import (
    LIFECYCLE_STAGES, LIFECYCLE_TRANSITIONS,
)

_INTERACTION_TYPES = {
    "email", "call", "meeting", "message", "followup", "note",
    "demo", "partnership", "other",
}
_DIRECTIONS = {"inbound", "outbound", "internal"}
_FOLLOWUP_STATUSES = {"pending", "accepted", "dismissed", "completed"}
_DRAFT_TYPES = {"intro", "partnership", "followup", "meeting",
                "product", "reengagement", "custom"}
_CONVERSION_OUTCOMES = {"converted", "lost"}


def _norm(s: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _domain(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    m = re.match(r"^https?://(?:www\.)?([^/?#]+)", url.strip().lower())
    return m.group(1) if m else None


class CrmValidationError(ValueError):
    """Raised when a CRM payload references another project's records."""


def _check_ref(session: Session, project_id: str, *,
               prospect_id: Optional[str] = None,
               organization_id: Optional[str] = None,
               contact_id: Optional[str] = None) -> None:
    """Enforce project ownership on every cross-reference."""
    if prospect_id:
        ok = session.execute(
            select(Prospect.id).where(
                Prospect.id == prospect_id,
                Prospect.project_id == project_id)).first()
        if not ok:
            raise CrmValidationError("prospect not in project")
    if organization_id:
        ok = session.execute(
            select(CrmOrganization.id).where(
                CrmOrganization.id == organization_id,
                CrmOrganization.project_id == project_id)).first()
        if not ok:
            raise CrmValidationError("organization not in project")
    if contact_id:
        ok = session.execute(
            select(CrmContact.id).where(
                CrmContact.id == contact_id,
                CrmContact.project_id == project_id)).first()
        if not ok:
            raise CrmValidationError("contact not in project")


def _get_project(session: Session, project_id: str):
    from app.database.models import Project
    return session.get(Project, project_id)


# ── Organizations ─────────────────────────────────────────────────────────

def list_orgs(session: Session, project_id: str, *,
                    q: Optional[str] = None, limit: int = 50,
                    offset: int = 0) -> tuple[list[Any], int]:
    stmt = select(CrmOrganization).where(
        CrmOrganization.project_id == project_id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(CrmOrganization.name.ilike(like))
    total = (session.execute(
        select(func.count()).select_from(stmt.subquery()))).scalar() or 0
    rows = (session.execute(
        stmt.order_by(CrmOrganization.created_at.desc())
        .limit(limit).offset(offset))).scalars().all()
    # contact counts
    out = []
    for o in rows:
        cc = (session.execute(
            select(func.count()).select_from(CrmContact).where(
                CrmContact.organization_id == o.id))).scalar() or 0
        d = {c: getattr(o, c) for c in (
            "id", "project_id", "prospect_id", "name", "website",
            "industry", "org_type", "geography", "description",
            "identity_confidence", "verification_status", "provenance",
            "created_at", "updated_at")}
        d["contact_count"] = cc
        out.append(d)
    return out, total


def create_org(session: Session, project_id: str,
                     data: dict[str, Any]) -> CrmOrganization:
    _check_ref(session, project_id, prospect_id=data.get("prospect_id"))
    # dedup: same normalized name or domain in project
    norm_name = _norm(data.get("name"))
    domain = _domain(data.get("website"))
    if norm_name or domain:
        conds = []
        if norm_name:
            conds.append(CrmOrganization.normalized_name == norm_name)
        if domain:
            conds.append(CrmOrganization.normalized_domain == domain)
        from sqlalchemy import or_
        existing = (session.execute(
            select(CrmOrganization).where(
                CrmOrganization.project_id == project_id,
                or_(*conds)))).scalars().first()
        if existing:
            return existing
    org = CrmOrganization(
        project_id=project_id,
        prospect_id=data.get("prospect_id"),
        name=data["name"],
        normalized_name=norm_name or None,
        normalized_domain=domain,
        website=data.get("website"),
        industry=data.get("industry"),
        org_type=data.get("org_type") or "organization",
        geography=data.get("geography"),
        description=data.get("description"),
        identity_confidence=data.get("identity_confidence"),
        verification_status=data.get("verification_status") or "unverified",
        provenance=data.get("provenance"),
        metadata_json=data.get("metadata"),
    )
    session.add(org)
    session.commit()
    session.refresh(org)
    return org


def get_org(session: Session, project_id: str,
                  org_id: str) -> Optional[CrmOrganization]:
    return (session.execute(
        select(CrmOrganization).where(
            CrmOrganization.id == org_id,
            CrmOrganization.project_id == project_id))).scalar_one_or_none()


def update_org(session: Session, project_id: str,
                     org_id: str, data: dict[str, Any]) -> Optional[CrmOrganization]:
    org = get_org(session, project_id, org_id)
    if not org:
        return None
    for k, v in data.items():
        if v is not None and hasattr(org, k):
            setattr(org, k, v)
    if data.get("name"):
        org.normalized_name = _norm(data["name"])
    if data.get("website") is not None:
        org.normalized_domain = _domain(data["website"])
    org.updated_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(org)
    return org


def delete_org(session: Session, project_id: str,
                     org_id: str) -> bool:
    org = get_org(session, project_id, org_id)
    if not org:
        return False
    session.delete(org)
    session.commit()
    return True


# ── Contacts ──────────────────────────────────────────────────────────────

def list_contacts(session: Session, project_id: str, *,
                        org_id: Optional[str] = None,
                        prospect_id: Optional[str] = None,
                        q: Optional[str] = None,
                        limit: int = 50, offset: int = 0
                        ) -> tuple[list[Any], int]:
    stmt = select(CrmContact).where(CrmContact.project_id == project_id)
    if org_id:
        stmt = stmt.where(CrmContact.organization_id == org_id)
    if prospect_id:
        stmt = stmt.where(CrmContact.prospect_id == prospect_id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(CrmContact.name.ilike(like))
    total = (session.execute(
        select(func.count()).select_from(stmt.subquery()))).scalar() or 0
    rows = (session.execute(
        stmt.order_by(CrmContact.created_at.desc())
        .limit(limit).offset(offset))).scalars().all()
    out = []
    for c in rows:
        org_name = None
        if c.organization_id:
            o = session.get(CrmOrganization, c.organization_id)
            org_name = o.name if o else None
        d = {col: getattr(c, col) for col in (
            "id", "project_id", "organization_id", "prospect_id", "name",
            "role", "email", "phone", "profile_url", "location", "source",
            "verification_status", "notes", "created_at", "updated_at")}
        d["organization_name"] = org_name
        out.append(d)
    return out, total


def create_contact(session: Session, project_id: str,
                         data: dict[str, Any]) -> CrmContact:
    _check_ref(session, project_id,
               organization_id=data.get("organization_id"),
               prospect_id=data.get("prospect_id"))
    norm = _norm(data.get("name"))
    if norm:
        existing = (session.execute(
            select(CrmContact).where(
                CrmContact.project_id == project_id,
                CrmContact.normalized_name == norm,
                CrmContact.organization_id ==
                data.get("organization_id")))).scalar_one_or_none()
        if existing:
            return existing
    c = CrmContact(
        project_id=project_id,
        organization_id=data.get("organization_id"),
        prospect_id=data.get("prospect_id"),
        name=data["name"],
        normalized_name=norm or None,
        role=data.get("role"),
        email=data.get("email"),
        phone=data.get("phone"),
        profile_url=data.get("profile_url"),
        location=data.get("location"),
        source=data.get("source"),
        verification_status=data.get("verification_status") or "unverified",
        notes=data.get("notes"),
        metadata_json=data.get("metadata"),
    )
    session.add(c)
    session.commit()
    session.refresh(c)
    return c


def get_contact(session: Session, project_id: str,
                      contact_id: str) -> Optional[CrmContact]:
    return (session.execute(
        select(CrmContact).where(
            CrmContact.id == contact_id,
            CrmContact.project_id == project_id))).scalar_one_or_none()


def update_contact(session: Session, project_id: str,
                         contact_id: str,
                         data: dict[str, Any]) -> Optional[CrmContact]:
    c = get_contact(session, project_id, contact_id)
    if not c:
        return None
    for k, v in data.items():
        if v is not None and hasattr(c, k):
            setattr(c, k, v)
    if data.get("name"):
        c.normalized_name = _norm(data["name"])
    c.updated_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(c)
    return c


def delete_contact(session: Session, project_id: str,
                         contact_id: str) -> bool:
    c = get_contact(session, project_id, contact_id)
    if not c:
        return False
    session.delete(c)
    session.commit()
    return True


# ── Lifecycle ─────────────────────────────────────────────────────────────

def transition_lifecycle(session: Session, project_id: str,
                               prospect_id: str, to_status: str,
                               *, reason: Optional[str] = None,
                               actor: str = "user"
                               ) -> tuple[Optional[Prospect], Optional[str]]:
    p = (session.execute(
        select(Prospect).where(
            Prospect.id == prospect_id,
            Prospect.project_id == project_id))).scalar_one_or_none()
    if not p:
        return None, "not_found"
    cur = (p.lifecycle_status or "new").lower()
    if cur == to_status:
        return p, None  # idempotent no-op
    allowed = LIFECYCLE_TRANSITIONS.get(cur, set())
    if to_status not in allowed:
        return None, f"invalid_transition:{cur}->{to_status}"
    session.add(CrmLifecycleHistory(
        project_id=project_id, prospect_id=prospect_id,
        from_status=cur, to_status=to_status, reason=reason, actor=actor))
    p.lifecycle_status = to_status
    p.updated_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(p)
    return p, None


def lifecycle_history(session: Session, project_id: str,
                            prospect_id: str) -> list[CrmLifecycleHistory]:
    return list((session.execute(
        select(CrmLifecycleHistory).where(
            CrmLifecycleHistory.prospect_id == prospect_id,
            CrmLifecycleHistory.project_id == project_id)
        .order_by(CrmLifecycleHistory.created_at.desc()))).scalars().all())


# ── Interactions ──────────────────────────────────────────────────────────

def create_interaction(session: Session, project_id: str,
                             data: dict[str, Any]) -> CrmInteraction:
    _check_ref(session, project_id,
               prospect_id=data.get("prospect_id"),
               organization_id=data.get("organization_id"),
               contact_id=data.get("contact_id"))
    itype = (data.get("interaction_type") or "note").lower()
    if itype not in _INTERACTION_TYPES:
        itype = "other"
    direction = (data.get("direction") or "internal").lower()
    if direction not in _DIRECTIONS:
        direction = "internal"
    ix = CrmInteraction(
        project_id=project_id,
        prospect_id=data.get("prospect_id"),
        organization_id=data.get("organization_id"),
        contact_id=data.get("contact_id"),
        interaction_type=itype, direction=direction,
        occurred_at=data["occurred_at"],
        summary=data["summary"][:500],
        notes=data.get("notes"), outcome=data.get("outcome"),
        next_action=data.get("next_action"), source=data.get("source"),
        created_by=data.get("created_by") or "default",
    )
    session.add(ix)
    session.commit()
    session.refresh(ix)
    return ix


def list_interactions(session: Session, project_id: str, *,
                            prospect_id: Optional[str] = None,
                            org_id: Optional[str] = None,
                            contact_id: Optional[str] = None,
                            limit: int = 100, offset: int = 0
                            ) -> tuple[list[Any], int]:
    stmt = select(CrmInteraction).where(
        CrmInteraction.project_id == project_id)
    if prospect_id:
        stmt = stmt.where(CrmInteraction.prospect_id == prospect_id)
    if org_id:
        stmt = stmt.where(CrmInteraction.organization_id == org_id)
    if contact_id:
        stmt = stmt.where(CrmInteraction.contact_id == contact_id)
    total = (session.execute(
        select(func.count()).select_from(stmt.subquery()))).scalar() or 0
    rows = (session.execute(
        stmt.order_by(CrmInteraction.occurred_at.desc())
        .limit(limit).offset(offset))).scalars().all()
    return rows, total


def get_interaction(session: Session, project_id: str,
                          ix_id: str) -> Optional[CrmInteraction]:
    return (session.execute(
        select(CrmInteraction).where(
            CrmInteraction.id == ix_id,
            CrmInteraction.project_id == project_id))).scalar_one_or_none()


def delete_interaction(session: Session, project_id: str,
                             ix_id: str) -> bool:
    ix = get_interaction(session, project_id, ix_id)
    if not ix:
        return False
    session.delete(ix)
    session.commit()
    return True


# ── Follow-ups ────────────────────────────────────────────────────────────

def create_followup(session: Session, project_id: str,
                          data: dict[str, Any]) -> CrmFollowup:
    _check_ref(session, project_id,
               prospect_id=data.get("prospect_id"),
               organization_id=data.get("organization_id"),
               contact_id=data.get("contact_id"))
    dedup = data.get("dedup_key")
    if dedup:
        existing = (session.execute(
            select(CrmFollowup).where(
                CrmFollowup.project_id == project_id,
                CrmFollowup.dedup_key == dedup,
                CrmFollowup.status == "pending"))).scalar_one_or_none()
        if existing:
            return existing
    f = CrmFollowup(
        project_id=project_id,
        prospect_id=data.get("prospect_id"),
        organization_id=data.get("organization_id"),
        contact_id=data.get("contact_id"),
        action=data["action"], reason=data.get("reason"),
        priority=data.get("priority") or "normal",
        due_at=data.get("due_at"), source=data.get("source") or "manual",
        dedup_key=dedup,
        metadata_json=data.get("metadata"),
    )
    session.add(f)
    session.commit()
    session.refresh(f)
    return f


def list_followups(session: Session, project_id: str, *,
                         status: Optional[str] = None,
                         prospect_id: Optional[str] = None,
                         limit: int = 100, offset: int = 0
                         ) -> tuple[list[Any], int]:
    stmt = select(CrmFollowup).where(CrmFollowup.project_id == project_id)
    if status:
        stmt = stmt.where(CrmFollowup.status == status)
    if prospect_id:
        stmt = stmt.where(CrmFollowup.prospect_id == prospect_id)
    total = (session.execute(
        select(func.count()).select_from(stmt.subquery()))).scalar() or 0
    rows = (session.execute(
        stmt.order_by(CrmFollowup.due_at.asc().nullslast(),
                      CrmFollowup.created_at.desc())
        .limit(limit).offset(offset))).scalars().all()
    return rows, total


def update_followup(session: Session, project_id: str,
                          fid: str, data: dict[str, Any]
                          ) -> Optional[CrmFollowup]:
    f = (session.execute(
        select(CrmFollowup).where(
            CrmFollowup.id == fid,
            CrmFollowup.project_id == project_id))).scalar_one_or_none()
    if not f:
        return None
    for k, v in data.items():
        if v is not None and hasattr(f, k):
            setattr(f, k, v)
    f.updated_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(f)
    return f


# ── Outreach drafts ───────────────────────────────────────────────────────

def create_draft(session: Session, project_id: str,
                       data: dict[str, Any]) -> CrmOutreachDraft:
    _check_ref(session, project_id,
               prospect_id=data.get("prospect_id"),
               organization_id=data.get("organization_id"),
               contact_id=data.get("contact_id"))
    dtype = (data.get("draft_type") or "custom").lower()
    if dtype not in _DRAFT_TYPES:
        dtype = "custom"
    d = CrmOutreachDraft(
        project_id=project_id,
        prospect_id=data.get("prospect_id"),
        organization_id=data.get("organization_id"),
        contact_id=data.get("contact_id"),
        draft_type=dtype,
        subject=data.get("subject"), body=data["body"],
        generation_source=data.get("generation_source") or "manual",
        context_refs=data.get("context_refs"),
        created_by=data.get("created_by") or "default",
    )
    session.add(d)
    session.commit()
    session.refresh(d)
    return d


def list_drafts(session: Session, project_id: str, *,
                      prospect_id: Optional[str] = None,
                      limit: int = 50, offset: int = 0
                      ) -> tuple[list[Any], int]:
    stmt = select(CrmOutreachDraft).where(
        CrmOutreachDraft.project_id == project_id)
    if prospect_id:
        stmt = stmt.where(CrmOutreachDraft.prospect_id == prospect_id)
    total = (session.execute(
        select(func.count()).select_from(stmt.subquery()))).scalar() or 0
    rows = (session.execute(
        stmt.order_by(CrmOutreachDraft.created_at.desc())
        .limit(limit).offset(offset))).scalars().all()
    return rows, total


def get_draft(session: Session, project_id: str,
                    did: str) -> Optional[CrmOutreachDraft]:
    return (session.execute(
        select(CrmOutreachDraft).where(
            CrmOutreachDraft.id == did,
            CrmOutreachDraft.project_id == project_id))).scalar_one_or_none()


def update_draft(session: Session, project_id: str,
                       did: str, data: dict[str, Any]
                       ) -> Optional[CrmOutreachDraft]:
    d = get_draft(session, project_id, did)
    if not d:
        return None
    for k, v in data.items():
        if v is not None and hasattr(d, k):
            setattr(d, k, v)
    d.updated_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(d)
    return d


# ── Conversions / losses ──────────────────────────────────────────────────

def create_conversion(session: Session, project_id: str,
                            data: dict[str, Any]) -> CrmConversion:
    outcome = (data.get("outcome") or "").lower()
    if outcome not in _CONVERSION_OUTCOMES:
        raise ValueError("outcome must be 'converted' or 'lost'")
    _check_ref(session, project_id,
               prospect_id=data.get("prospect_id"),
               organization_id=data.get("organization_id"),
               contact_id=data.get("contact_id"))
    # Duplicate prevention: identical prospect+outcome+timestamp rejected.
    if data.get("prospect_id"):
        dup = session.execute(
            select(CrmConversion.id).where(
                CrmConversion.project_id == project_id,
                CrmConversion.prospect_id == data["prospect_id"],
                CrmConversion.outcome == outcome,
                CrmConversion.occurred_at == data["occurred_at"])
        ).first()
        if dup:
            raise CrmValidationError("duplicate conversion record")
    cv = CrmConversion(
        project_id=project_id,
        prospect_id=data.get("prospect_id"),
        organization_id=data.get("organization_id"),
        contact_id=data.get("contact_id"),
        outcome=outcome,
        conversion_type=data.get("conversion_type"),
        occurred_at=data["occurred_at"],
        value=data.get("value"), currency=data.get("currency"),
        loss_reason=data.get("loss_reason"), notes=data.get("notes"),
        source=data.get("source"),
        created_by=data.get("created_by") or "default",
    )
    session.add(cv)
    # Keep lifecycle consistent: a recorded conversion/loss drives the
    # prospect's pipeline stage through the validated transition path.
    if data.get("prospect_id"):
        target = "converted" if outcome == "converted" else "lost"
        transition_lifecycle(
            session, project_id, data["prospect_id"], target,
            reason=f"conversion record {cv.id}", actor="system")
    session.commit()
    session.refresh(cv)
    return cv


def list_conversions(session: Session, project_id: str, *,
                           limit: int = 100, offset: int = 0
                           ) -> tuple[list[Any], int]:
    stmt = select(CrmConversion).where(
        CrmConversion.project_id == project_id)
    total = (session.execute(
        select(func.count()).select_from(stmt.subquery()))).scalar() or 0
    rows = (session.execute(
        stmt.order_by(CrmConversion.occurred_at.desc())
        .limit(limit).offset(offset))).scalars().all()
    return rows, total


# ── Relationship intelligence (deterministic) ─────────────────────────────

def relationship_summary(session: Session, project_id: str,
                               prospect_id: str) -> Optional[dict[str, Any]]:
    p = (session.execute(
        select(Prospect).where(
            Prospect.id == prospect_id,
            Prospect.project_id == project_id))).scalar_one_or_none()
    if not p:
        return None
    meta = p.metadata_json or {}
    entity = meta.get("entity") or {}
    interactions, _ = list_interactions(
        session, project_id, prospect_id=prospect_id, limit=50)
    followups, _ = list_followups(
        session, project_id, prospect_id=prospect_id, status="pending")
    drafts, _ = list_drafts(
        session, project_id, prospect_id=prospect_id)
    last_ix = interactions[0].occurred_at if interactions else None
    days_since = (datetime.now(timezone.utc) - last_ix).days \
        if last_ix else None
    n_ix = len(interactions)
    engagement = ("high" if n_ix >= 4 else
                  "medium" if n_ix >= 2 else
                  "low" if n_ix == 1 else "none")
    missing = []
    if not p.description:
        missing.append("description")
    if not (meta.get("entity") or {}).get("classification"):
        missing.append("entity_classification")
    if entity.get("confidence", 0) < 0.5:
        missing.append("identity_confidence")
    contacts, _ = list_contacts(
        session, project_id, prospect_id=prospect_id, limit=10)
    if not contacts:
        missing.append("contacts")
    orgs, _ = list_orgs(session, project_id, limit=200)
    linked_org = next((o for o in orgs
                       if o.get("prospect_id") == prospect_id), None)
    if not linked_org:
        missing.append("organization")
    risks = []
    if entity.get("classification") in ("article_only", "unidentified"):
        risks.append("identity_unverified")
    if p.lifecycle_status == "lost":
        risks.append("previously_lost")
    recommended = None
    if p.lifecycle_status == "new":
        recommended = "qualify_prospect"
    elif p.lifecycle_status == "qualified" and not interactions:
        recommended = "initial_outreach"
    elif days_since is not None and days_since > 14 and \
            p.lifecycle_status in ("contacted", "engaged"):
        recommended = "reengage"
    elif followups:
        recommended = "complete_followup"
    interests = []
    if p.description:
        for kw in ("hiring", "staffing", "scheduling", "payroll",
                   "part-time", "part time"):
            if kw in p.description.lower():
                interests.append(kw)
                break
    return {
        "prospect_id": p.id, "prospect_name": p.name,
        "lifecycle_status": p.lifecycle_status,
        "identity_confidence": float(entity.get("confidence") or 0) or None,
        "identity_classification": entity.get("classification"),
        "verification_status": p.verification_status,
        "qualification_score": p.qualification_score,
        "engagement_level": engagement,
        "last_interaction_at": last_ix.isoformat() if last_ix else None,
        "open_followups": len(followups),
        "pending_drafts": sum(1 for d in drafts
                              if d.status == "draft"),
        "known_interests": interests,
        "missing_info": missing,
        "recommended_action": recommended,
        "risks": risks,
        "organization": linked_org["name"] if linked_org else None,
        "contacts_count": len(contacts),
    }


# ── Follow-up generation (deterministic, idempotent) ──────────────────────

def generate_followups(session: Session, project_id: str, *,
                             prospect_id: Optional[str] = None,
                             max_per_prospect: int = 3
                             ) -> dict[str, int]:
    """Deterministic recommendations with dedup_key idempotency."""
    if prospect_id:
        prospects = [(session.execute(
            select(Prospect).where(
                Prospect.id == prospect_id,
                Prospect.project_id == project_id))).scalar_one_or_none()]
        prospects = [p for p in prospects if p]
    else:
        prospects = list(session.execute(
            select(Prospect).where(
                Prospect.project_id == project_id,
                Prospect.lifecycle_status.in_(
                    ["new", "qualified", "contacted", "engaged"]))
            .limit(100)).scalars().all())
    created = 0
    skipped = 0
    for p in prospects:
        entity = (p.metadata_json or {}).get("entity") or {}
        interactions, _ = list_interactions(
            session, project_id, prospect_id=p.id, limit=20)
        last_ix = interactions[0].occurred_at if interactions else None
        cands: list[tuple[str, str, str, Optional[datetime]]] = []
        cls = entity.get("classification")
        if cls in ("article_only", "unidentified"):
            cands.append(("review_identity",
                          "Identity unverified — review before outreach",
                          "high", None))
        elif p.lifecycle_status == "new" and \
                p.qualification_score and p.qualification_score >= 60:
            cands.append(("qualify",
                          "High score — qualify and gather org details",
                          "normal", None))
        if p.lifecycle_status in ("contacted", "engaged") and \
                (last_ix is None or
                 (datetime.now(timezone.utc) - last_ix).days > 14):
            cands.append(("followup",
                          "No recent interaction — schedule follow-up",
                          "normal",
                          datetime.now(timezone.utc) + timedelta(days=3)))
        if p.lifecycle_status == "qualified" and not interactions:
            cands.append(("initial_contact",
                          "Qualified but untouched — prepare outreach",
                          "normal", None))
        for key, action, prio, due in cands[:max_per_prospect]:
            dk = f"{p.id}:{key}"
            before = (session.execute(
                select(func.count()).select_from(CrmFollowup).where(
                    CrmFollowup.project_id == project_id,
                    CrmFollowup.dedup_key == dk)).scalar() or 0)
            if before:
                skipped += 1
                continue
            create_followup(session, project_id, {
                "prospect_id": p.id, "action": action,
                "reason": f"auto:{key} for {p.name[:80]}",
                "priority": prio, "due_at": due,
                "source": "auto", "dedup_key": dk,
            })
            created += 1
    return {"created": created, "skipped_duplicate": skipped}


# ── Outreach draft generation (deterministic templates) ───────────────────

def generate_draft(session: Session, project_id: str, *,
                         prospect_id: str, draft_type: str = "intro",
                         contact_id: Optional[str] = None,
                         project=None) -> CrmOutreachDraft:
    p = (session.execute(
        select(Prospect).where(
            Prospect.id == prospect_id,
            Prospect.project_id == project_id))).scalar_one_or_none()
    if not p:
        raise ValueError("prospect not found")
    entity = (p.metadata_json or {}).get("entity") or {}
    pname = p.name
    industry = p.industry or "your industry"
    geo = p.geography or "your area"
    score = float(p.qualification_score or 0)
    dtype = draft_type if draft_type in _DRAFT_TYPES else "custom"
    greeting = "Hi there"
    if contact_id:
        c = get_contact(session, project_id, contact_id)
        if c and c.name:
            greeting = f"Hi {c.name.split()[0]}"
            if c.role:
                greeting += f" ({c.role})"
    ctx = {"prospect_id": prospect_id, "draft_type": dtype,
           "identity_classification": entity.get("classification"),
           "qualification_score": score}
    bodies = {
        "intro": (
            f"{greeting},\n\n"
            f"I'm reaching out from {project.name if project else 'our team'} "
            f"— we help {industry} organizations in {geo} with "
            f"workforce and scheduling. We noticed {pname} may be a fit "
            f"and would welcome a short conversation.\n\n"
            f"Would you be open to a 15-minute call next week?\n\n"
            f"Best regards"),
        "followup": (
            f"{greeting},\n\n"
            f"Following up on my earlier note about {pname}. "
            f"Happy to share a quick overview of how teams in {industry} "
            f"use our platform — no commitment needed.\n\n"
            f"Best regards"),
        "meeting": (
            f"{greeting},\n\n"
            f"Would you be available for a brief meeting to discuss how "
            f"{pname} could benefit from our {industry} solution in {geo}? "
            f"I can work around your schedule.\n\n"
            f"Best regards"),
        "partnership": (
            f"{greeting},\n\n"
            f"We're exploring partnership opportunities with organizations "
            f"like {pname} in {industry}. I'd value 20 minutes to hear "
            f"about your goals and see if there's a fit.\n\n"
            f"Best regards"),
        "reengagement": (
            f"{greeting},\n\n"
            f"It's been a while since we connected about {pname}. "
            f"We've since helped similar {industry} teams — worth a quick "
            f"catch-up?\n\n"
            f"Best regards"),
        "product": (
            f"{greeting},\n\n"
            f"Quick note on what we do: our platform helps {industry} "
            f"organizations in {geo} streamline operations. "
            f"Relevant to {pname}? Happy to show you in 10 minutes.\n\n"
            f"Best regards"),
    }
    body = bodies.get(dtype, bodies["intro"])
    subject = f"{dtype.replace('_',' ').title()} — {pname[:60]}"
    d = create_draft(session, project_id, {
        "prospect_id": prospect_id, "contact_id": contact_id,
        "draft_type": dtype, "subject": subject, "body": body,
        "generation_source": "template", "context_refs": ctx,
    })
    return d


# ── Stats ─────────────────────────────────────────────────────────────────

def crm_stats(session: Session, project_id: str) -> dict[str, Any]:
    prospects = list((session.execute(
        select(Prospect).where(
            Prospect.project_id == project_id))).scalars().all())
    by_lifecycle: dict[str, int] = {}
    for p in prospects:
        s = p.lifecycle_status or "new"
        by_lifecycle[s] = by_lifecycle.get(s, 0) + 1
    orgs = (session.execute(
        select(func.count()).select_from(CrmOrganization).where(
            CrmOrganization.project_id == project_id))).scalar() or 0
    contacts = (session.execute(
        select(func.count()).select_from(CrmContact).where(
            CrmContact.project_id == project_id))).scalar() or 0
    ixs = (session.execute(
        select(func.count()).select_from(CrmInteraction).where(
            CrmInteraction.project_id == project_id))).scalar() or 0
    fups = (session.execute(
        select(func.count()).select_from(CrmFollowup).where(
            CrmFollowup.project_id == project_id,
            CrmFollowup.status == "pending"))).scalar() or 0
    now = datetime.now(timezone.utc)
    overdue = (session.execute(
        select(func.count()).select_from(CrmFollowup).where(
            CrmFollowup.project_id == project_id,
            CrmFollowup.status == "pending",
            CrmFollowup.due_at < now))).scalar() or 0
    drafts = (session.execute(
        select(func.count()).select_from(CrmOutreachDraft).where(
            CrmOutreachDraft.project_id == project_id))).scalar() or 0
    convs = (session.execute(
        select(func.count()).select_from(CrmConversion).where(
            CrmConversion.project_id == project_id,
            CrmConversion.outcome == "converted"))).scalar() or 0
    losses = (session.execute(
        select(func.count()).select_from(CrmConversion).where(
            CrmConversion.project_id == project_id,
            CrmConversion.outcome == "lost"))).scalar() or 0
    return {
        "total_prospects": len(prospects), "by_lifecycle": by_lifecycle,
        "organizations": orgs, "contacts": contacts,
        "interactions": ixs, "pending_followups": fups,
        "overdue_followups": overdue, "drafts": drafts,
        "conversions": convs, "losses": losses,
    }

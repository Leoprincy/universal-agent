"""Stage 20: Full-Spectrum Cybersecurity Intelligence & Security Research API.

Endpoints for security research cases, threat hunting, remediation,
offensive security engagements, lab environments, and vulnerability analysis.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, and_
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session, get_current_identity
from app.database.models import (
    SecurityResearchCase,
    SecurityResearchEvidence,
    SecurityLabEnvironment,
    SecurityLabSnapshot,
    SecurityOffensiveEngagement,
    SecurityAttackPath,
    SecurityVulnerabilityChain,
    SecurityRemediationPlan,
    SecurityThreatHunt,
    SecurityIoC,
    SecurityAuditEvent,
    Project,
)
from app.services.security_research import SecurityResearchService
from app.services.threat_hunting import ThreatHuntingService
from app.services.remediation import RemediationService
from app.services.offensive_security import OffensiveSecurityService
from app.services.lab_environment import LabEnvironmentService
from app.services.vulnerability_analysis import VulnerabilityAnalysisService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/security-research", tags=["security-research"])


# ── Request/Response Models ────────────────────────────────────────────────


class ResearchCaseCreate(BaseModel):
    case_type: str = Field(..., description="Type of research case")
    title: str = Field(..., max_length=300)
    description: Optional[str] = None
    priority: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    assigned_to: Optional[str] = None
    scope_id: Optional[str] = None
    engagement_id: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None


class ResearchCaseUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None
    priority: Optional[str] = None
    assigned_to: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None


class EvidenceCreate(BaseModel):
    evidence_type: str = Field(..., description="Type of evidence")
    title: str = Field(..., max_length=300)
    description: Optional[str] = None
    content_hash: Optional[str] = None
    source_type: str = Field(default="manual")
    source_reference: Optional[str] = None
    confidence: str = Field(default="medium", pattern="^(high|medium|low|unverified)$")
    metadata: Optional[dict[str, Any]] = None


class EvidenceValidation(BaseModel):
    validation_status: str = Field(..., pattern="^(validated|rejected|superseded)$")
    notes: Optional[str] = None


class ThreatHuntCreate(BaseModel):
    name: str = Field(..., max_length=300)
    hunt_type: str = Field(..., description="Type of threat hunt")
    description: Optional[str] = None
    hypothesis: Optional[str] = None
    scope: Optional[dict[str, Any]] = None
    queries: Optional[list[dict[str, Any]]] = None


class IoCIngest(BaseModel):
    ioc_type: str = Field(..., description="Type of IoC")
    value: str = Field(..., max_length=500)
    description: Optional[str] = None
    source: str = Field(default="manual")
    source_reference: Optional[str] = None
    confidence: str = Field(default="medium", pattern="^(high|medium|low|unverified)$")
    first_seen: Optional[datetime] = None
    expiration_date: Optional[datetime] = None
    tags: Optional[list[str]] = None
    metadata: Optional[dict[str, Any]] = None


class RemediationPlanCreate(BaseModel):
    name: str = Field(..., max_length=300)
    plan_type: str = Field(..., description="Type of remediation plan")
    description: Optional[str] = None
    priority: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    target_finding_id: Optional[str] = None
    target_risk_item_id: Optional[str] = None
    remediation_steps: Optional[list[dict[str, Any]]] = None
    rollback_procedure: Optional[dict[str, Any]] = None


class OffensiveEngagementCreate(BaseModel):
    scope_id: str = Field(..., description="Authorization scope ID")
    name: str = Field(..., max_length=200)
    engagement_type: str = Field(..., description="Type of engagement")
    description: Optional[str] = None
    authorization_document: Optional[str] = None
    authorized_targets: Optional[list[dict[str, Any]]] = None
    excluded_targets: Optional[list[str]] = None
    permitted_activities: Optional[list[str]] = None
    resource_limits: Optional[dict[str, Any]] = None
    expires_at: Optional[datetime] = None


class LabEnvironmentCreate(BaseModel):
    name: str = Field(..., max_length=200)
    environment_type: str = Field(..., description="Type of environment")
    description: Optional[str] = None
    isolation_level: str = Field(default="high", pattern="^(low|medium|high|maximum)$")
    network_isolated: bool = True
    has_production_credentials: bool = False
    resource_limits: Optional[dict[str, Any]] = None
    configuration: Optional[dict[str, Any]] = None
    expires_at: Optional[datetime] = None


class LabSnapshotCreate(BaseModel):
    environment_id: str = Field(..., description="Environment ID")
    name: str = Field(..., max_length=200)
    snapshot_type: str = Field(..., description="Type of snapshot")
    description: Optional[str] = None


class AttackPathCreate(BaseModel):
    name: str = Field(..., max_length=300)
    path_type: str = Field(..., description="Type of attack path")
    description: Optional[str] = None
    confidence: str = Field(default="theoretical", pattern="^(verified|inferred|theoretical|speculative)$")
    steps: Optional[list[dict[str, Any]]] = None
    entry_point_id: Optional[str] = None
    target_asset_id: Optional[str] = None
    vulnerabilities: Optional[list[str]] = None
    mitigations: Optional[list[str]] = None
    evidence: Optional[dict[str, Any]] = None


class VulnerabilityChainCreate(BaseModel):
    name: str = Field(..., max_length=300)
    chain_type: str = Field(..., description="Type of vulnerability chain")
    description: Optional[str] = None
    vulnerabilities: Optional[list[dict[str, Any]]] = None
    attack_path_id: Optional[str] = None
    impact_assessment: Optional[dict[str, Any]] = None
    mitigation_steps: Optional[list[dict[str, Any]]] = None
    evidence: Optional[dict[str, Any]] = None


# ── Research Case Endpoints ────────────────────────────────────────────────


@router.post("/projects/{project_id}/cases", response_model=dict)
async def create_research_case(
    project_id: str,
    request: ResearchCaseCreate,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Create a new security research case."""
    service = SecurityResearchService(db)
    case = service.create_case(
        project_id=project_id,
        case_type=request.case_type,
        title=request.title,
        description=request.description,
        priority=request.priority,
        assigned_to=request.assigned_to,
        scope_id=request.scope_id,
        engagement_id=request.engagement_id,
        metadata=request.metadata,
        created_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": case.id, "status": case.status, "created_at": case.created_at}


@router.get("/projects/{project_id}/cases", response_model=list[dict])
async def list_research_cases(
    project_id: str,
    case_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    priority: Optional[str] = Query(None),
    assigned_to: Optional[str] = Query(None),
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """List research cases for a project."""
    service = SecurityResearchService(db)
    cases = service.list_cases(
        project_id=project_id,
        case_type=case_type,
        status=status,
        priority=priority,
        assigned_to=assigned_to,
        limit=limit,
    )
    return [
        {
            "id": case.id,
            "case_type": case.case_type,
            "title": case.title,
            "status": case.status,
            "priority": case.priority,
            "assigned_to": case.assigned_to,
            "created_at": case.created_at,
        }
        for case in cases
    ]


@router.get("/projects/{project_id}/cases/{case_id}", response_model=dict)
async def get_research_case(
    project_id: str,
    case_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get a specific research case."""
    service = SecurityResearchService(db)
    case = service.get_case(case_id, project_id)
    return {
        "id": case.id,
        "case_type": case.case_type,
        "title": case.title,
        "description": case.description,
        "status": case.status,
        "priority": case.priority,
        "assigned_to": case.assigned_to,
        "scope_id": case.scope_id,
        "engagement_id": case.engagement_id,
        "metadata": case.metadata_json,
        "started_at": case.started_at,
        "completed_at": case.completed_at,
        "created_at": case.created_at,
        "updated_at": case.updated_at,
    }


@router.put("/projects/{project_id}/cases/{case_id}", response_model=dict)
async def update_research_case(
    project_id: str,
    case_id: str,
    request: ResearchCaseUpdate,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Update a research case."""
    service = SecurityResearchService(db)
    updates = request.model_dump(exclude_unset=True)
    case = service.update_case(
        case_id=case_id,
        project_id=project_id,
        updates=updates,
        updated_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": case.id, "status": case.status, "updated_at": case.updated_at}


@router.delete("/projects/{project_id}/cases/{case_id}")
async def delete_research_case(
    project_id: str,
    case_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Delete a research case."""
    service = SecurityResearchService(db)
    service.delete_case(
        case_id=case_id,
        project_id=project_id,
        deleted_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"status": "deleted"}


# ── Evidence Endpoints ─────────────────────────────────────────────────────


@router.post("/projects/{project_id}/cases/{case_id}/evidence", response_model=dict)
async def add_evidence(
    project_id: str,
    case_id: str,
    request: EvidenceCreate,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Add evidence to a research case."""
    service = SecurityResearchService(db)
    evidence = service.add_evidence(
        case_id=case_id,
        project_id=project_id,
        evidence_type=request.evidence_type,
        title=request.title,
        description=request.description,
        content_hash=request.content_hash,
        source_type=request.source_type,
        source_reference=request.source_reference,
        confidence=request.confidence,
        metadata=request.metadata,
        collected_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": evidence.id, "validation_status": evidence.validation_status}


@router.get("/projects/{project_id}/cases/{case_id}/evidence", response_model=list[dict])
async def list_evidence(
    project_id: str,
    case_id: str,
    evidence_type: Optional[str] = Query(None),
    validation_status: Optional[str] = Query(None),
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """List evidence for a research case."""
    service = SecurityResearchService(db)
    evidence_list = service.list_evidence(
        case_id=case_id,
        project_id=project_id,
        evidence_type=evidence_type,
        validation_status=validation_status,
        limit=limit,
    )
    return [
        {
            "id": evidence.id,
            "evidence_type": evidence.evidence_type,
            "title": evidence.title,
            "confidence": evidence.confidence,
            "validation_status": evidence.validation_status,
            "collected_at": evidence.collected_at,
        }
        for evidence in evidence_list
    ]


@router.post("/projects/{project_id}/evidence/{evidence_id}/validate", response_model=dict)
async def validate_evidence(
    project_id: str,
    evidence_id: str,
    request: EvidenceValidation,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Validate or reject evidence."""
    service = SecurityResearchService(db)
    evidence = service.validate_evidence(
        evidence_id=evidence_id,
        project_id=project_id,
        validation_status=request.validation_status,
        validated_by=user.email if hasattr(user, 'email') else "system",
        notes=request.notes,
    )
    return {"id": evidence.id, "validation_status": evidence.validation_status}


# ── Threat Hunting Endpoints ───────────────────────────────────────────────


@router.post("/projects/{project_id}/hunts", response_model=dict)
async def create_threat_hunt(
    project_id: str,
    request: ThreatHuntCreate,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Create a new threat hunting session."""
    service = ThreatHuntingService(db)
    hunt = service.create_hunt(
        project_id=project_id,
        name=request.name,
        hunt_type=request.hunt_type,
        description=request.description,
        hypothesis=request.hypothesis,
        scope=request.scope,
        queries=request.queries,
        created_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": hunt.id, "status": hunt.status}


@router.get("/projects/{project_id}/hunts", response_model=list[dict])
async def list_threat_hunts(
    project_id: str,
    hunt_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """List threat hunting sessions."""
    service = ThreatHuntingService(db)
    hunts = service.list_hunts(
        project_id=project_id,
        hunt_type=hunt_type,
        status=status,
        limit=limit,
    )
    return [
        {
            "id": hunt.id,
            "name": hunt.name,
            "hunt_type": hunt.hunt_type,
            "status": hunt.status,
            "confidence": hunt.confidence,
            "created_at": hunt.created_at,
        }
        for hunt in hunts
    ]


@router.post("/projects/{project_id}/hunts/{hunt_id}/execute", response_model=dict)
async def execute_threat_hunt(
    project_id: str,
    hunt_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Execute a threat hunting session."""
    service = ThreatHuntingService(db)
    hunt = service.execute_hunt(hunt_id, project_id)
    return {
        "id": hunt.id,
        "status": hunt.status,
        "confidence": hunt.confidence,
        "findings_count": len(hunt.findings_json),
    }


# ── IoC Endpoints ──────────────────────────────────────────────────────────


@router.post("/projects/{project_id}/iocs", response_model=dict)
async def ingest_ioc(
    project_id: str,
    request: IoCIngest,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Ingest an indicator of compromise."""
    service = ThreatHuntingService(db)
    ioc = service.ingest_ioc(
        project_id=project_id,
        ioc_type=request.ioc_type,
        value=request.value,
        description=request.description,
        source=request.source,
        source_reference=request.source_reference,
        confidence=request.confidence,
        first_seen=request.first_seen,
        expiration_date=request.expiration_date,
        tags=request.tags,
        metadata=request.metadata,
    )
    return {"id": ioc.id, "is_active": ioc.is_active}


@router.get("/projects/{project_id}/iocs", response_model=list[dict])
async def list_iocs(
    project_id: str,
    ioc_type: Optional[str] = Query(None),
    confidence: Optional[str] = Query(None),
    is_active: Optional[bool] = Query(None),
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """List IoCs for a project."""
    service = ThreatHuntingService(db)
    iocs = service.list_iocs(
        project_id=project_id,
        ioc_type=ioc_type,
        confidence=confidence,
        is_active=is_active,
        limit=limit,
    )
    return [
        {
            "id": ioc.id,
            "ioc_type": ioc.ioc_type,
            "value": ioc.value,
            "confidence": ioc.confidence,
            "is_active": ioc.is_active,
            "first_seen": ioc.first_seen,
            "last_seen": ioc.last_seen,
        }
        for ioc in iocs
    ]


@router.post("/projects/{project_id}/iocs/{ioc_id}/deactivate", response_model=dict)
async def deactivate_ioc(
    project_id: str,
    ioc_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Deactivate an IoC."""
    service = ThreatHuntingService(db)
    ioc = service.deactivate_ioc(ioc_id, project_id)
    return {"id": ioc.id, "is_active": ioc.is_active}


# ── Remediation Plan Endpoints ─────────────────────────────────────────────


@router.post("/projects/{project_id}/remediation", response_model=dict)
async def create_remediation_plan(
    project_id: str,
    request: RemediationPlanCreate,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Create a new remediation plan."""
    service = RemediationService(db)
    plan = service.create_plan(
        project_id=project_id,
        name=request.name,
        plan_type=request.plan_type,
        description=request.description,
        priority=request.priority,
        target_finding_id=request.target_finding_id,
        target_risk_item_id=request.target_risk_item_id,
        remediation_steps=request.remediation_steps,
        rollback_procedure=request.rollback_procedure,
        created_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": plan.id, "status": plan.status}


@router.get("/projects/{project_id}/remediation", response_model=list[dict])
async def list_remediation_plans(
    project_id: str,
    plan_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    priority: Optional[str] = Query(None),
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """List remediation plans."""
    service = RemediationService(db)
    plans = service.list_plans(
        project_id=project_id,
        plan_type=plan_type,
        status=status,
        priority=priority,
        limit=limit,
    )
    return [
        {
            "id": plan.id,
            "name": plan.name,
            "plan_type": plan.plan_type,
            "status": plan.status,
            "priority": plan.priority,
            "verification_status": plan.verification_status,
            "created_at": plan.created_at,
        }
        for plan in plans
    ]


@router.post("/projects/{project_id}/remediation/{plan_id}/approve", response_model=dict)
async def approve_remediation_plan(
    project_id: str,
    plan_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Approve a remediation plan."""
    service = RemediationService(db)
    plan = service.approve_plan(
        plan_id=plan_id,
        project_id=project_id,
        approved_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": plan.id, "status": plan.status}


@router.post("/projects/{project_id}/remediation/{plan_id}/execute", response_model=dict)
async def execute_remediation_plan(
    project_id: str,
    plan_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Execute a remediation plan."""
    service = RemediationService(db)
    plan = service.execute_plan(
        plan_id=plan_id,
        project_id=project_id,
        executed_by=user.email if hasattr(user, 'email') else "system",
    )
    return {
        "id": plan.id,
        "status": plan.status,
        "verification_status": plan.verification_status,
    }


@router.post("/projects/{project_id}/remediation/{plan_id}/rollback", response_model=dict)
async def rollback_remediation_plan(
    project_id: str,
    plan_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Rollback a remediation plan."""
    service = RemediationService(db)
    plan = service.rollback_plan(
        plan_id=plan_id,
        project_id=project_id,
        rolled_back_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": plan.id, "status": plan.status}


@router.get("/projects/{project_id}/findings/{finding_id}/recommendations", response_model=list[dict])
async def get_remediation_recommendations(
    project_id: str,
    finding_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get remediation recommendations for a finding."""
    service = RemediationService(db)
    recommendations = service.generate_recommendations(project_id, finding_id)
    return recommendations


# ── Offensive Security Engagement Endpoints ────────────────────────────────


@router.post("/projects/{project_id}/engagements", response_model=dict)
async def create_offensive_engagement(
    project_id: str,
    request: OffensiveEngagementCreate,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Create a new offensive security engagement."""
    service = OffensiveSecurityService(db)
    engagement = service.create_engagement(
        project_id=project_id,
        scope_id=request.scope_id,
        name=request.name,
        engagement_type=request.engagement_type,
        description=request.description,
        authorization_document=request.authorization_document,
        authorized_targets=request.authorized_targets,
        excluded_targets=request.excluded_targets,
        permitted_activities=request.permitted_activities,
        resource_limits=request.resource_limits,
        expires_at=request.expires_at,
        created_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": engagement.id, "status": engagement.status}


@router.get("/projects/{project_id}/engagements", response_model=list[dict])
async def list_offensive_engagements(
    project_id: str,
    engagement_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """List offensive security engagements."""
    service = OffensiveSecurityService(db)
    engagements = service.list_engagements(
        project_id=project_id,
        engagement_type=engagement_type,
        status=status,
        limit=limit,
    )
    return [
        {
            "id": engagement.id,
            "name": engagement.name,
            "engagement_type": engagement.engagement_type,
            "status": engagement.status,
            "kill_switch_enabled": engagement.kill_switch_enabled,
            "created_at": engagement.created_at,
        }
        for engagement in engagements
    ]


@router.post("/projects/{project_id}/engagements/{engagement_id}/authorize", response_model=dict)
async def authorize_engagement(
    project_id: str,
    engagement_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Authorize an engagement."""
    service = OffensiveSecurityService(db)
    engagement = service.authorize_engagement(
        engagement_id=engagement_id,
        project_id=project_id,
        approved_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": engagement.id, "status": engagement.status}


@router.post("/projects/{project_id}/engagements/{engagement_id}/start", response_model=dict)
async def start_engagement(
    project_id: str,
    engagement_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Start an authorized engagement."""
    service = OffensiveSecurityService(db)
    engagement = service.start_engagement(
        engagement_id=engagement_id,
        project_id=project_id,
        started_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": engagement.id, "status": engagement.status}


@router.post("/projects/{project_id}/engagements/{engagement_id}/pause", response_model=dict)
async def pause_engagement(
    project_id: str,
    engagement_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Pause an active engagement."""
    service = OffensiveSecurityService(db)
    engagement = service.pause_engagement(
        engagement_id=engagement_id,
        project_id=project_id,
        paused_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": engagement.id, "status": engagement.status}


@router.post("/projects/{project_id}/engagements/{engagement_id}/resume", response_model=dict)
async def resume_engagement(
    project_id: str,
    engagement_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Resume a paused engagement."""
    service = OffensiveSecurityService(db)
    engagement = service.resume_engagement(
        engagement_id=engagement_id,
        project_id=project_id,
        resumed_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": engagement.id, "status": engagement.status}


@router.post("/projects/{project_id}/engagements/{engagement_id}/complete", response_model=dict)
async def complete_engagement(
    project_id: str,
    engagement_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Complete an engagement."""
    service = OffensiveSecurityService(db)
    engagement = service.complete_engagement(
        engagement_id=engagement_id,
        project_id=project_id,
        completed_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": engagement.id, "status": engagement.status}


@router.post("/projects/{project_id}/engagements/{engagement_id}/terminate", response_model=dict)
async def terminate_engagement(
    project_id: str,
    engagement_id: str,
    reason: str = Query(...),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Terminate an engagement immediately."""
    service = OffensiveSecurityService(db)
    engagement = service.terminate_engagement(
        engagement_id=engagement_id,
        project_id=project_id,
        terminated_by=user.email if hasattr(user, 'email') else "system",
        reason=reason,
    )
    return {"id": engagement.id, "status": engagement.status}


@router.post("/projects/{project_id}/engagements/{engagement_id}/kill-switch", response_model=dict)
async def toggle_kill_switch(
    project_id: str,
    engagement_id: str,
    enabled: bool = Query(...),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Enable or disable the kill switch."""
    service = OffensiveSecurityService(db)
    if enabled:
        engagement = service.enable_kill_switch(
            engagement_id=engagement_id,
            project_id=project_id,
            enabled_by=user.email if hasattr(user, 'email') else "system",
        )
    else:
        engagement = service.disable_kill_switch(
            engagement_id=engagement_id,
            project_id=project_id,
            disabled_by=user.email if hasattr(user, 'email') else "system",
        )
    return {"id": engagement.id, "kill_switch_enabled": engagement.kill_switch_enabled}


@router.post("/projects/{project_id}/engagements/{engagement_id}/validate-target", response_model=dict)
async def validate_target(
    project_id: str,
    engagement_id: str,
    target: str = Query(...),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Validate if a target is within the engagement scope."""
    service = OffensiveSecurityService(db)
    is_valid = service.validate_target(engagement_id, project_id, target)
    return {"target": target, "is_valid": is_valid}


# ── Lab Environment Endpoints ──────────────────────────────────────────────


@router.post("/projects/{project_id}/lab/environments", response_model=dict)
async def create_lab_environment(
    project_id: str,
    request: LabEnvironmentCreate,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Create a new lab environment."""
    service = LabEnvironmentService(db)
    env = service.create_environment(
        project_id=project_id,
        name=request.name,
        environment_type=request.environment_type,
        description=request.description,
        isolation_level=request.isolation_level,
        network_isolated=request.network_isolated,
        has_production_credentials=request.has_production_credentials,
        resource_limits=request.resource_limits,
        configuration=request.configuration,
        expires_at=request.expires_at,
        created_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": env.id, "status": env.status}


@router.get("/projects/{project_id}/lab/environments", response_model=list[dict])
async def list_lab_environments(
    project_id: str,
    environment_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """List lab environments."""
    service = LabEnvironmentService(db)
    environments = service.list_environments(
        project_id=project_id,
        environment_type=environment_type,
        status=status,
        limit=limit,
    )
    return [
        {
            "id": env.id,
            "name": env.name,
            "environment_type": env.environment_type,
            "status": env.status,
            "isolation_level": env.isolation_level,
            "network_isolated": env.network_isolated,
            "created_at": env.created_at,
        }
        for env in environments
    ]


@router.post("/projects/{project_id}/lab/environments/{env_id}/activate", response_model=dict)
async def activate_lab_environment(
    project_id: str,
    env_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Activate a lab environment."""
    service = LabEnvironmentService(db)
    env = service.activate_environment(
        env_id=env_id,
        project_id=project_id,
        activated_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": env.id, "status": env.status}


@router.post("/projects/{project_id}/lab/environments/{env_id}/pause", response_model=dict)
async def pause_lab_environment(
    project_id: str,
    env_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Pause a lab environment."""
    service = LabEnvironmentService(db)
    env = service.pause_environment(
        env_id=env_id,
        project_id=project_id,
        paused_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": env.id, "status": env.status}


@router.post("/projects/{project_id}/lab/environments/{env_id}/stop", response_model=dict)
async def stop_lab_environment(
    project_id: str,
    env_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Stop a lab environment."""
    service = LabEnvironmentService(db)
    env = service.stop_environment(
        env_id=env_id,
        project_id=project_id,
        stopped_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": env.id, "status": env.status}


@router.post("/projects/{project_id}/lab/environments/{env_id}/destroy", response_model=dict)
async def destroy_lab_environment(
    project_id: str,
    env_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Destroy a lab environment."""
    service = LabEnvironmentService(db)
    env = service.destroy_environment(
        env_id=env_id,
        project_id=project_id,
        destroyed_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": env.id, "status": env.status}


# ── Lab Snapshot Endpoints ─────────────────────────────────────────────────


@router.post("/projects/{project_id}/lab/snapshots", response_model=dict)
async def create_lab_snapshot(
    project_id: str,
    request: LabSnapshotCreate,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Create a snapshot of a lab environment."""
    service = LabEnvironmentService(db)
    snapshot = service.create_snapshot(
        project_id=project_id,
        environment_id=request.environment_id,
        name=request.name,
        snapshot_type=request.snapshot_type,
        description=request.description,
        created_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": snapshot.id, "status": snapshot.status}


@router.get("/projects/{project_id}/lab/environments/{env_id}/snapshots", response_model=list[dict])
async def list_lab_snapshots(
    project_id: str,
    env_id: str,
    snapshot_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """List snapshots for an environment."""
    service = LabEnvironmentService(db)
    snapshots = service.list_snapshots(
        environment_id=env_id,
        project_id=project_id,
        snapshot_type=snapshot_type,
        status=status,
        limit=limit,
    )
    return [
        {
            "id": snapshot.id,
            "name": snapshot.name,
            "snapshot_type": snapshot.snapshot_type,
            "status": snapshot.status,
            "size_bytes": snapshot.size_bytes,
            "created_at": snapshot.created_at,
        }
        for snapshot in snapshots
    ]


@router.post("/projects/{project_id}/lab/snapshots/{snapshot_id}/restore", response_model=dict)
async def restore_lab_snapshot(
    project_id: str,
    snapshot_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Restore a snapshot."""
    service = LabEnvironmentService(db)
    snapshot = service.restore_snapshot(
        snapshot_id=snapshot_id,
        project_id=project_id,
        restored_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": snapshot.id, "status": snapshot.status}


@router.delete("/projects/{project_id}/lab/snapshots/{snapshot_id}", response_model=dict)
async def delete_lab_snapshot(
    project_id: str,
    snapshot_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Delete a snapshot."""
    service = LabEnvironmentService(db)
    snapshot = service.delete_snapshot(
        snapshot_id=snapshot_id,
        project_id=project_id,
        deleted_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": snapshot.id, "status": snapshot.status}


# ── Vulnerability Analysis Endpoints ───────────────────────────────────────


@router.post("/projects/{project_id}/attack-paths", response_model=dict)
async def create_attack_path(
    project_id: str,
    request: AttackPathCreate,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Create a new attack path."""
    service = VulnerabilityAnalysisService(db)
    path = service.create_attack_path(
        project_id=project_id,
        name=request.name,
        path_type=request.path_type,
        description=request.description,
        confidence=request.confidence,
        steps=request.steps,
        entry_point_id=request.entry_point_id,
        target_asset_id=request.target_asset_id,
        vulnerabilities=request.vulnerabilities,
        mitigations=request.mitigations,
        evidence=request.evidence,
        created_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": path.id, "risk_score": float(path.risk_score)}


@router.get("/projects/{project_id}/attack-paths", response_model=list[dict])
async def list_attack_paths(
    project_id: str,
    path_type: Optional[str] = Query(None),
    confidence: Optional[str] = Query(None),
    min_risk: Optional[float] = Query(None),
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """List attack paths."""
    service = VulnerabilityAnalysisService(db)
    paths = service.list_attack_paths(
        project_id=project_id,
        path_type=path_type,
        confidence=confidence,
        min_risk=min_risk,
        limit=limit,
    )
    return [
        {
            "id": path.id,
            "name": path.name,
            "path_type": path.path_type,
            "confidence": path.confidence,
            "risk_score": float(path.risk_score),
            "created_at": path.created_at,
        }
        for path in paths
    ]


@router.post("/projects/{project_id}/vulnerability-chains", response_model=dict)
async def create_vulnerability_chain(
    project_id: str,
    request: VulnerabilityChainCreate,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Create a new vulnerability chain."""
    service = VulnerabilityAnalysisService(db)
    chain = service.create_vulnerability_chain(
        project_id=project_id,
        name=request.name,
        chain_type=request.chain_type,
        description=request.description,
        vulnerabilities=request.vulnerabilities,
        attack_path_id=request.attack_path_id,
        impact_assessment=request.impact_assessment,
        mitigation_steps=request.mitigation_steps,
        evidence=request.evidence,
        created_by=user.email if hasattr(user, 'email') else "system",
    )
    return {"id": chain.id, "severity": chain.severity}


@router.get("/projects/{project_id}/vulnerability-chains", response_model=list[dict])
async def list_vulnerability_chains(
    project_id: str,
    chain_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    severity: Optional[str] = Query(None),
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """List vulnerability chains."""
    service = VulnerabilityAnalysisService(db)
    chains = service.list_vulnerability_chains(
        project_id=project_id,
        chain_type=chain_type,
        status=status,
        severity=severity,
        limit=limit,
    )
    return [
        {
            "id": chain.id,
            "name": chain.name,
            "chain_type": chain.chain_type,
            "status": chain.status,
            "severity": chain.severity,
            "created_at": chain.created_at,
        }
        for chain in chains
    ]


@router.get("/projects/{project_id}/attack-surface", response_model=dict)
async def analyze_attack_surface(
    project_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Analyze the attack surface for a project."""
    service = VulnerabilityAnalysisService(db)
    analysis = service.analyze_attack_surface(project_id)
    return analysis


@router.get("/projects/{project_id}/attack-paths/discovered", response_model=list[dict])
async def discover_attack_paths(
    project_id: str,
    max_depth: int = Query(5, le=10),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Discover potential attack paths through the asset graph."""
    service = VulnerabilityAnalysisService(db)
    paths = service.find_attack_paths(project_id, max_depth)
    return paths

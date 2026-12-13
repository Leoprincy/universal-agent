"""Autonomy API routes for advanced permission intelligence."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session, get_current_identity
from app.services.autonomy import AutonomyService
from app.services.resource_governor import ResourceGovernor
from app.database.models import AutonomyDecision, AutonomyConfig, ApprovalRequest

router = APIRouter(prefix="/autonomy", tags=["autonomy"])


# ── Request/Response Models ────────────────────────────────────────────────


class AutonomyConfigCreate(BaseModel):
    """Create or update autonomy configuration."""
    global_level: str = Field(default="A", pattern="^[ABC]$")
    action_levels: Optional[dict[str, str]] = None
    action_overrides: Optional[dict[str, str]] = None
    daily_budget_usd: Optional[float] = None
    monthly_budget_usd: Optional[float] = None
    max_concurrent_actions: int = Field(default=5, ge=1, le=100)
    max_actions_per_hour: int = Field(default=100, ge=1, le=10000)
    max_execution_time_seconds: int = Field(default=3600, ge=60, le=86400)
    max_retries: int = Field(default=3, ge=0, le=10)
    require_approval_for_external: bool = True
    require_approval_for_financial: bool = True
    require_approval_for_destructive: bool = True


class AutonomyConfigResponse(BaseModel):
    """Autonomy configuration response."""
    id: str
    project_id: str
    global_level: str
    action_levels: dict[str, str]
    action_overrides: dict[str, str]
    daily_budget_usd: Optional[float]
    monthly_budget_usd: Optional[float]
    max_concurrent_actions: int
    max_actions_per_hour: int
    max_execution_time_seconds: int
    max_retries: int
    require_approval_for_external: bool
    require_approval_for_financial: bool
    require_approval_for_destructive: bool
    created_at: datetime
    updated_at: datetime


class ActionRequest(BaseModel):
    """Request an autonomous action."""
    requesting_agent: str = Field(..., min_length=1, max_length=100)
    action_type: str = Field(..., min_length=1, max_length=100)
    action_category: str = Field(..., min_length=1, max_length=50)
    action_description: str = Field(..., min_length=1, max_length=1000)
    action_payload: Optional[dict[str, Any]] = None
    estimated_cost: Optional[float] = None
    project_context: Optional[dict[str, Any]] = None


class DecisionResponse(BaseModel):
    """Autonomy decision response."""
    id: str
    project_id: str
    requesting_agent: str
    action_type: str
    action_category: str
    action_description: str
    action_payload: Optional[dict[str, Any]]
    technical_feasible: bool
    technical_notes: Optional[str]
    authorized: bool
    authorization_reason: Optional[str]
    risk_score: float
    risk_classification: str
    risk_factors: Optional[dict[str, Any]]
    autonomy_level: str
    approval_id: Optional[str]
    approval_status: Optional[str]
    resource_reservation_id: Optional[str]
    estimated_cost: Optional[float]
    actual_cost: Optional[float]
    decision: str
    decision_reason: str
    execution_status: Optional[str]
    execution_result: Optional[dict[str, Any]]
    execution_error: Optional[str]
    decided_at: datetime
    executed_at: Optional[datetime]
    completed_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime


class ApprovalRequestResponse(BaseModel):
    """Approval request response."""
    id: str
    project_id: str
    decision_id: str
    action_type: str
    action_description: str
    risk_score: float
    risk_classification: str
    approval_scope: Optional[dict[str, Any]]
    status: str
    decided_by: Optional[str]
    decided_at: Optional[datetime]
    decision_reason: Optional[str]
    expires_at: Optional[datetime]
    approval_version: int
    created_at: datetime
    updated_at: datetime


class ResourceStatusResponse(BaseModel):
    """Resource status response."""
    project_id: str
    config: dict[str, Any]
    reservations: dict[str, Any]
    current_concurrent: int
    actions_last_hour: int
    daily_spent: float
    monthly_spent: float


# ── Configuration Endpoints ────────────────────────────────────────────────


@router.get("/projects/{project_id}/config", response_model=AutonomyConfigResponse)
def get_autonomy_config(
    project_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get autonomy configuration for a project."""
    governor = ResourceGovernor(db)
    config = governor.get_autonomy_config(project_id)
    if not config:
        raise HTTPException(status_code=404, detail="Autonomy config not found")

    return AutonomyConfigResponse(
        id=config.id,
        project_id=config.project_id,
        global_level=config.global_level,
        action_levels=config.action_levels_json or {},
        action_overrides=config.action_overrides_json or {},
        daily_budget_usd=float(config.daily_budget_usd) if config.daily_budget_usd else None,
        monthly_budget_usd=float(config.monthly_budget_usd) if config.monthly_budget_usd else None,
        max_concurrent_actions=config.max_concurrent_actions,
        max_actions_per_hour=config.max_actions_per_hour,
        max_execution_time_seconds=config.max_execution_time_seconds,
        max_retries=config.max_retries,
        require_approval_for_external=config.require_approval_for_external,
        require_approval_for_financial=config.require_approval_for_financial,
        require_approval_for_destructive=config.require_approval_for_destructive,
        created_at=config.created_at,
        updated_at=config.updated_at,
    )


@router.put("/projects/{project_id}/config", response_model=AutonomyConfigResponse)
def upsert_autonomy_config(
    project_id: str,
    data: AutonomyConfigCreate,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Create or update autonomy configuration for a project."""
    governor = ResourceGovernor(db)
    config = governor.create_autonomy_config(
        project_id=project_id,
        global_level=data.global_level,
        action_levels=data.action_levels,
        action_overrides=data.action_overrides,
        daily_budget_usd=data.daily_budget_usd,
        monthly_budget_usd=data.monthly_budget_usd,
        max_concurrent_actions=data.max_concurrent_actions,
        max_actions_per_hour=data.max_actions_per_hour,
        max_execution_time_seconds=data.max_execution_time_seconds,
        max_retries=data.max_retries,
        require_approval_for_external=data.require_approval_for_external,
        require_approval_for_financial=data.require_approval_for_financial,
        require_approval_for_destructive=data.require_approval_for_destructive,
    )

    return AutonomyConfigResponse(
        id=config.id,
        project_id=config.project_id,
        global_level=config.global_level,
        action_levels=config.action_levels_json or {},
        action_overrides=config.action_overrides_json or {},
        daily_budget_usd=float(config.daily_budget_usd) if config.daily_budget_usd else None,
        monthly_budget_usd=float(config.monthly_budget_usd) if config.monthly_budget_usd else None,
        max_concurrent_actions=config.max_concurrent_actions,
        max_actions_per_hour=config.max_actions_per_hour,
        max_execution_time_seconds=config.max_execution_time_seconds,
        max_retries=config.max_retries,
        require_approval_for_external=config.require_approval_for_external,
        require_approval_for_financial=config.require_approval_for_financial,
        require_approval_for_destructive=config.require_approval_for_destructive,
        created_at=config.created_at,
        updated_at=config.updated_at,
    )


# ── Decision Endpoints ────────────────────────────────────────────────────


@router.post("/projects/{project_id}/decisions", response_model=DecisionResponse)
def request_action(
    project_id: str,
    data: ActionRequest,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Request an autonomous action decision."""
    service = AutonomyService(db)
    decision = service.request_action(
        project_id=project_id,
        requesting_agent=data.requesting_agent,
        action_type=data.action_type,
        action_category=data.action_category,
        action_description=data.action_description,
        action_payload=data.action_payload,
        estimated_cost=data.estimated_cost,
        project_context=data.project_context,
    )

    return _decision_to_response(decision)


@router.get("/projects/{project_id}/decisions", response_model=list[DecisionResponse])
def list_decisions(
    project_id: str,
    status: Optional[str] = Query(None),
    autonomy_level: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """List autonomy decisions for a project."""
    service = AutonomyService(db)
    decisions = service.list_decisions(
        project_id=project_id,
        status=status,
        autonomy_level=autonomy_level,
        limit=limit,
        offset=offset,
    )
    return [_decision_to_response(d) for d in decisions]


@router.get("/decisions/{decision_id}", response_model=DecisionResponse)
def get_decision(
    decision_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get a specific decision."""
    service = AutonomyService(db)
    decision = service.get_decision(decision_id)
    if not decision:
        raise HTTPException(status_code=404, detail="Decision not found")
    return _decision_to_response(decision)


@router.post("/decisions/{decision_id}/approve", response_model=DecisionResponse)
def approve_decision(
    decision_id: str,
    approver: str = Query(...),
    reason: Optional[str] = Query(None),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Approve a pending decision."""
    service = AutonomyService(db)
    try:
        decision = service.approve_decision(decision_id, approver, reason)
        return _decision_to_response(decision)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/decisions/{decision_id}/reject", response_model=DecisionResponse)
def reject_decision(
    decision_id: str,
    rejector: str = Query(...),
    reason: Optional[str] = Query(None),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Reject a pending decision."""
    service = AutonomyService(db)
    try:
        decision = service.reject_decision(decision_id, rejector, reason)
        return _decision_to_response(decision)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/decisions/{decision_id}/execute", response_model=DecisionResponse)
def execute_decision(
    decision_id: str,
    executor: str = Query(...),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Execute an approved decision."""
    service = AutonomyService(db)
    try:
        decision = service.execute_decision(decision_id, executor)
        return _decision_to_response(decision)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── Approval Endpoints ────────────────────────────────────────────────────


@router.get("/projects/{project_id}/approvals", response_model=list[ApprovalRequestResponse])
def list_approvals(
    project_id: str,
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """List approval requests for a project."""
    from sqlalchemy import select, and_

    query = select(ApprovalRequest).where(
        ApprovalRequest.project_id == project_id
    )
    if status:
        query = query.where(ApprovalRequest.status == status)
    query = query.order_by(ApprovalRequest.created_at.desc())

    approvals = db.scalars(query).all()
    return [_approval_to_response(a) for a in approvals]


@router.post("/approvals/{approval_id}/revoke")
def revoke_approval(
    approval_id: str,
    reason: str = Query(...),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Revoke an approval."""
    service = AutonomyService(db)
    success = service.revoke_approval(approval_id, reason)
    if not success:
        raise HTTPException(status_code=400, detail="Cannot revoke approval")
    return {"status": "revoked", "approval_id": approval_id}


# ── Resource Status ────────────────────────────────────────────────────────


@router.get("/projects/{project_id}/resources", response_model=ResourceStatusResponse)
def get_resource_status(
    project_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get resource status for a project."""
    governor = ResourceGovernor(db)
    status = governor.get_resource_status(project_id)
    return ResourceStatusResponse(**status)


# ── Maintenance Endpoints ─────────────────────────────────────────────────


@router.post("/maintenance/expire-approvals")
def expire_approvals(
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Expire old approval requests."""
    service = AutonomyService(db)
    count = service.expire_old_approvals()
    governor = ResourceGovernor(db)
    expired_reservations = governor.expire_old_reservations()
    return {
        "expired_approvals": count,
        "expired_reservations": expired_reservations,
    }


# ── Helper Functions ───────────────────────────────────────────────────────


def _decision_to_response(decision: AutonomyDecision) -> DecisionResponse:
    """Convert decision model to response."""
    return DecisionResponse(
        id=decision.id,
        project_id=decision.project_id,
        requesting_agent=decision.requesting_agent,
        action_type=decision.action_type,
        action_category=decision.action_category,
        action_description=decision.action_description,
        action_payload=decision.action_payload_json,
        technical_feasible=decision.technical_feasible,
        technical_notes=decision.technical_notes,
        authorized=decision.authorized,
        authorization_reason=decision.authorization_reason,
        risk_score=float(decision.risk_score),
        risk_classification=decision.risk_classification,
        risk_factors=decision.risk_factors_json,
        autonomy_level=decision.autonomy_level,
        approval_id=decision.approval_id,
        approval_status=decision.approval_status,
        resource_reservation_id=decision.resource_reservation_id,
        estimated_cost=float(decision.estimated_cost) if decision.estimated_cost else None,
        actual_cost=float(decision.actual_cost) if decision.actual_cost else None,
        decision=decision.decision,
        decision_reason=decision.decision_reason,
        execution_status=decision.execution_status,
        execution_result=decision.execution_result_json,
        execution_error=decision.execution_error,
        decided_at=decision.decided_at,
        executed_at=decision.executed_at,
        completed_at=decision.completed_at,
        created_at=decision.created_at,
        updated_at=decision.updated_at,
    )


def _approval_to_response(approval: ApprovalRequest) -> ApprovalRequestResponse:
    """Convert approval model to response."""
    return ApprovalRequestResponse(
        id=approval.id,
        project_id=approval.project_id,
        decision_id=approval.decision_id,
        action_type=approval.action_type,
        action_description=approval.action_description,
        risk_score=float(approval.risk_score),
        risk_classification=approval.risk_classification,
        approval_scope=approval.approval_scope_json,
        status=approval.status,
        decided_by=approval.decided_by,
        decided_at=approval.decided_at,
        decision_reason=approval.decision_reason,
        expires_at=approval.expires_at,
        approval_version=approval.approval_version,
        created_at=approval.created_at,
        updated_at=approval.updated_at,
    )

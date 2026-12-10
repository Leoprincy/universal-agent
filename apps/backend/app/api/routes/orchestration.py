"""Stage 15.7 — orchestration API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.dependencies import (
    AuthIdentity,
    get_current_identity,
    get_db_session,
)
from app.services.orchestration import OrchestrationService
from app.services.portfolio_governance import PortfolioGovernanceError
from fastapi import HTTPException

router = APIRouter()


class StepSpec(BaseModel):
    project_id: str
    action: str
    depends_on: list[int] = []
    priority: int = 0
    deadline: str | None = None
    required_capability: str | None = None
    requires_approval: bool = False
    expected_outcome: str | None = None
    risk: str | None = None
    payload: dict[str, Any] | None = None


class RunCreate(BaseModel):
    objective: str
    steps: list[StepSpec]
    idempotency_key: str | None = None


def _svc(session: Session) -> OrchestrationService:
    return OrchestrationService(session)


def _err(exc: PortfolioGovernanceError):
    status = 404 if exc.code == "not_found" else 422
    raise HTTPException(
        status_code=status,
        detail={"code": exc.code, "message": exc.message})


@router.post("/orchestration/runs", status_code=201)
def create_run(
    body: RunCreate,
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    try:
        result = _svc(session).create_run(
            identity.owner, body.objective,
            [s.model_dump() for s in body.steps],
            idempotency_key=body.idempotency_key,
            actor=identity.owner,
        )
        session.commit()
        return result
    except PortfolioGovernanceError as exc:
        session.rollback()
        _err(exc)


@router.get("/orchestration/runs")
def list_runs(
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    return _svc(session).list_runs(identity.owner)


@router.get("/orchestration/runs/{run_id}")
def get_run(
    run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    try:
        return _svc(session).get_run(run_id, identity.owner)
    except PortfolioGovernanceError as exc:
        _err(exc)


@router.post("/orchestration/runs/{run_id}/start")
def start_run(
    run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    try:
        result = _svc(session).start(run_id, identity.owner)
        session.commit()
        return result
    except PortfolioGovernanceError as exc:
        session.rollback()
        _err(exc)


@router.post("/orchestration/runs/{run_id}/pause")
def pause_run(
    run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    try:
        result = _svc(session).pause(run_id, identity.owner)
        session.commit()
        return result
    except PortfolioGovernanceError as exc:
        session.rollback()
        _err(exc)


@router.post("/orchestration/runs/{run_id}/resume")
def resume_run(
    run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    try:
        result = _svc(session).resume(run_id, identity.owner)
        session.commit()
        return result
    except PortfolioGovernanceError as exc:
        session.rollback()
        _err(exc)


@router.post("/orchestration/runs/{run_id}/cancel")
def cancel_run(
    run_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    try:
        result = _svc(session).cancel(run_id, identity.owner)
        session.commit()
        return result
    except PortfolioGovernanceError as exc:
        session.rollback()
        _err(exc)


# ── Stage 15.8: governance ───────────────────────────────────────────────


class ApprovalRequest(BaseModel):
    evidence: dict | None = None
    expected_cost: float | None = None
    risks: dict | None = None
    scope: dict | None = None


class ApprovalDecision(BaseModel):
    approve: bool
    reason: str | None = None


class GlobalControlUpdate(BaseModel):
    paused: bool | None = None
    execution_disabled: bool | None = None
    reason: str | None = None


@router.get("/orchestration/control")
def get_control(
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    return _svc(session).get_global_control()


@router.post("/orchestration/control")
def set_control(
    body: GlobalControlUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    result = _svc(session).set_global_control(
        paused=body.paused,
        execution_disabled=body.execution_disabled,
        reason=body.reason, actor=identity.owner,
    )
    session.commit()
    return result


@router.post("/orchestration/steps/{step_id}/approval")
def request_step_approval(
    step_id: str,
    body: ApprovalRequest,
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    try:
        result = _svc(session).request_approval(
            step_id, identity.owner, evidence=body.evidence,
            expected_cost=body.expected_cost, risks=body.risks,
            scope=body.scope,
        )
        session.commit()
        return result
    except PortfolioGovernanceError as exc:
        session.rollback()
        _err(exc)


@router.post("/orchestration/approvals/{approval_id}/decision")
def decide_step_approval(
    approval_id: str,
    body: ApprovalDecision,
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    try:
        result = _svc(session).decide_approval(
            approval_id, identity.owner, approve=body.approve,
            actor=identity.owner, reason=body.reason,
        )
        session.commit()
        return result
    except PortfolioGovernanceError as exc:
        session.rollback()
        _err(exc)

"""Autonomy Decision Service - orchestrates autonomous decision-making.

Combines risk assessment, resource governance, and approval workflows
to make autonomous decisions about action execution.
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Any, Optional
from decimal import Decimal

from sqlalchemy import select, and_, or_
from sqlalchemy.orm import Session

from app.database.models import (
    AutonomyConfig,
    AutonomyDecision,
    ApprovalRequest,
    ResourceReservation,
    Project,
)
from app.services.risk_engine import RiskEngine, RiskAssessment, RiskLevel, ActionCategory
from app.services.resource_governor import ResourceGovernor


class AutonomyService:
    """Autonomous decision-making service."""

    def __init__(self, session: Session):
        self._session = session
        self._risk_engine = RiskEngine()
        self._resource_governor = ResourceGovernor(session)

    def request_action(
        self,
        project_id: str,
        requesting_agent: str,
        action_type: str,
        action_category: str,
        action_description: str,
        action_payload: Optional[dict[str, Any]] = None,
        estimated_cost: Optional[float] = None,
        project_context: Optional[dict[str, Any]] = None,
    ) -> AutonomyDecision:
        """Request an autonomous action decision.

        This is the main entry point for autonomous action requests.
        It evaluates risk, checks permissions, reserves resources, and
        determines the appropriate autonomy level.
        """
        action_payload = action_payload or {}
        project_context = project_context or {}

        # 1. Assess technical feasibility
        technical_feasible, technical_notes = self._assess_technical_feasibility(
            action_type, action_payload, project_context
        )

        # 2. Assess risk
        risk_assessment = self._risk_engine.assess_risk(
            action_type=action_type,
            action_category=action_category,
            action_description=action_description,
            action_payload=action_payload,
            project_context=project_context,
        )

        # 3. Determine autonomy level
        autonomy_level = self._resource_governor.get_autonomy_level(
            project_id, action_type, action_category
        )

        # 4. Check authorization
        authorized, auth_reason = self._check_authorization(
            project_id, action_type, action_category, risk_assessment, autonomy_level
        )

        # 5. Create decision record
        decision = AutonomyDecision(
            project_id=project_id,
            requesting_agent=requesting_agent,
            action_type=action_type,
            action_category=action_category,
            action_description=action_description,
            action_payload_json=action_payload,
            technical_feasible=technical_feasible,
            technical_notes=technical_notes,
            authorized=authorized,
            authorization_reason=auth_reason,
            risk_score=risk_assessment.overall_score,
            risk_classification=risk_assessment.classification.value,
            risk_factors_json={
                "factors": [
                    {
                        "name": f.name,
                        "score": f.score,
                        "weight": f.weight,
                        "explanation": f.explanation,
                        "evidence": f.evidence,
                    }
                    for f in risk_assessment.factors
                ],
                "hard_restrictions": risk_assessment.hard_restrictions,
                "requires_approval": risk_assessment.requires_approval,
                "approval_reason": risk_assessment.approval_reason,
            },
            autonomy_level=autonomy_level,
            estimated_cost=estimated_cost,
            decision="pending",  # Will be updated
            decision_reason="",  # Will be updated
        )
        self._session.add(decision)
        self._session.flush()  # Get the ID

        # 6. Make decision based on autonomy level and risk
        decision_result = self._make_decision(
            decision, risk_assessment, autonomy_level, authorized, technical_feasible
        )

        # 7. Update decision record
        decision.decision = decision_result["decision"]
        decision.decision_reason = decision_result["reason"]

        # 8. Handle approval if required
        if decision_result["requires_approval"]:
            approval = self._create_approval_request(decision, risk_assessment)
            decision.approval_id = approval.id
            decision.approval_status = approval.status

        # 9. Reserve resources if approved
        if decision_result["decision"] == "approved":
            self._reserve_resources(decision, action_payload, estimated_cost)

        self._session.commit()
        self._session.refresh(decision)
        return decision

    def _assess_technical_feasibility(
        self,
        action_type: str,
        payload: dict[str, Any],
        context: dict[str, Any],
    ) -> tuple[bool, Optional[str]]:
        """Assess if action is technically feasible."""
        # Basic feasibility checks
        # In a real system, this would check if required resources exist,
        # if the action is supported, etc.

        # Check for obviously invalid actions
        if not action_type or len(action_type.strip()) == 0:
            return False, "Empty action type"

        # Check for required payload fields based on action type
        required_fields = self._get_required_fields(action_type)
        for field in required_fields:
            if field not in payload:
                return False, f"Missing required field: {field}"

        return True, "Action is technically feasible"

    def _get_required_fields(self, action_type: str) -> list[str]:
        """Get required fields for an action type."""
        # This would be more sophisticated in production
        field_requirements = {
            "send_email": ["to", "subject", "body"],
            "publish_post": ["content", "platform"],
            "query_database": ["query"],
            "api_call": ["endpoint", "method"],
            "financial_transaction": ["amount", "currency", "recipient"],
        }
        return field_requirements.get(action_type, [])

    def _check_authorization(
        self,
        project_id: str,
        action_type: str,
        action_category: str,
        risk_assessment: RiskAssessment,
        autonomy_level: str,
    ) -> tuple[bool, Optional[str]]:
        """Check if action is authorized."""
        # Level A: Fully autonomous - internal operations only
        if autonomy_level == "A":
            if action_category in ["external_action", "financial", "destructive", "communication"]:
                return False, "Level A cannot perform external/financial/destructive actions"
            return True, "Authorized for autonomous execution"

        # Level B: Pre-authorized - within configured limits
        if autonomy_level == "B":
            if risk_assessment.requires_approval:
                return False, "Requires approval even at Level B"
            return True, "Pre-authorized within limits"

        # Level C: Explicit approval required
        if autonomy_level == "C":
            return False, "Requires explicit human approval"

        return False, "Unknown autonomy level"

    def _make_decision(
        self,
        decision: AutonomyDecision,
        risk_assessment: RiskAssessment,
        autonomy_level: str,
        authorized: bool,
        technical_feasible: bool,
    ) -> dict[str, Any]:
        """Make the final decision."""
        # Check technical feasibility first
        if not technical_feasible:
            return {
                "decision": "denied",
                "reason": f"Technical infeasibility: {decision.technical_notes}",
                "requires_approval": False,
            }

        # Check authorization
        if not authorized:
            if autonomy_level == "C" or risk_assessment.requires_approval:
                return {
                    "decision": "pending_approval",
                    "reason": f"Requires approval: {decision.authorization_reason}",
                    "requires_approval": True,
                }
            else:
                return {
                    "decision": "denied",
                    "reason": f"Not authorized: {decision.authorization_reason}",
                    "requires_approval": False,
                }

        # Check risk level
        if risk_assessment.classification in [RiskLevel.HIGH, RiskLevel.CRITICAL]:
            return {
                "decision": "pending_approval",
                "reason": f"High risk requires approval: {risk_assessment.explanation}",
                "requires_approval": True,
            }

        # All checks passed - approve
        return {
            "decision": "approved",
            "reason": "All checks passed - approved for execution",
            "requires_approval": False,
        }

    def _create_approval_request(
        self,
        decision: AutonomyDecision,
        risk_assessment: RiskAssessment,
    ) -> ApprovalRequest:
        """Create an approval request for a decision."""
        # Check for existing pending approval (avoid duplicates)
        existing = self._session.scalar(
            select(ApprovalRequest).where(
                and_(
                    ApprovalRequest.decision_id == decision.id,
                    ApprovalRequest.status == "pending",
                )
            )
        )
        if existing:
            return existing

        approval = ApprovalRequest(
            project_id=decision.project_id,
            decision_id=decision.id,
            action_type=decision.action_type,
            action_description=decision.action_description,
            risk_score=decision.risk_score,
            risk_classification=decision.risk_classification,
            approval_scope_json={
                "action_payload": decision.action_payload_json,
                "estimated_cost": float(decision.estimated_cost) if decision.estimated_cost else None,
                "autonomy_level": decision.autonomy_level,
            },
            status="pending",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=24),  # 24 hour expiry
        )
        self._session.add(approval)
        self._session.flush()
        return approval

    def _reserve_resources(
        self,
        decision: AutonomyDecision,
        action_payload: dict[str, Any],
        estimated_cost: Optional[float],
    ) -> None:
        """Reserve resources for an approved action."""
        # Reserve budget if there's a cost
        if estimated_cost and estimated_cost > 0:
            reservation, error = self._resource_governor.reserve_resource(
                project_id=decision.project_id,
                decision_id=decision.id,
                resource_type="budget",
                amount=estimated_cost,
                unit="USD",
                idempotency_key=f"budget-{decision.id}",
                expires_in_seconds=3600,  # 1 hour
            )
            if reservation:
                decision.resource_reservation_id = reservation.id

        # Reserve concurrent slot
        reservation, error = self._resource_governor.reserve_resource(
            project_id=decision.project_id,
            decision_id=decision.id,
            resource_type="concurrent_slots",
            amount=1,
            unit="slot",
            idempotency_key=f"concurrent-{decision.id}",
            expires_in_seconds=3600,
        )
        if reservation and not decision.resource_reservation_id:
            decision.resource_reservation_id = reservation.id

    def approve_decision(
        self,
        decision_id: str,
        approver: str,
        reason: Optional[str] = None,
    ) -> AutonomyDecision:
        """Approve a pending decision."""
        decision = self._session.get(AutonomyDecision, decision_id)
        if not decision:
            raise ValueError("Decision not found")

        if decision.decision != "pending_approval":
            raise ValueError(f"Decision is not pending approval: {decision.decision}")

        # Find and update approval request
        approval = self._session.scalar(
            select(ApprovalRequest).where(
                and_(
                    ApprovalRequest.decision_id == decision_id,
                    ApprovalRequest.status == "pending",
                )
            )
        )
        if approval:
            approval.status = "approved"
            approval.decided_by = approver
            approval.decided_at = datetime.now(timezone.utc)
            approval.decision_reason = reason
            approval.approval_version += 1

        # Update decision
        decision.decision = "approved"
        decision.approval_status = "approved"
        decision.decision_reason = f"Approved by {approver}: {reason or 'No reason provided'}"

        # Reserve resources now that it's approved
        self._reserve_resources(
            decision,
            decision.action_payload_json or {},
            float(decision.estimated_cost) if decision.estimated_cost else None,
        )

        self._session.commit()
        self._session.refresh(decision)
        return decision

    def reject_decision(
        self,
        decision_id: str,
        rejector: str,
        reason: Optional[str] = None,
    ) -> AutonomyDecision:
        """Reject a pending decision."""
        decision = self._session.get(AutonomyDecision, decision_id)
        if not decision:
            raise ValueError("Decision not found")

        if decision.decision != "pending_approval":
            raise ValueError(f"Decision is not pending approval: {decision.decision}")

        # Find and update approval request
        approval = self._session.scalar(
            select(ApprovalRequest).where(
                and_(
                    ApprovalRequest.decision_id == decision_id,
                    ApprovalRequest.status == "pending",
                )
            )
        )
        if approval:
            approval.status = "rejected"
            approval.decided_by = rejector
            approval.decided_at = datetime.now(timezone.utc)
            approval.decision_reason = reason
            approval.approval_version += 1

        # Update decision
        decision.decision = "denied"
        decision.approval_status = "rejected"
        decision.decision_reason = f"Rejected by {rejector}: {reason or 'No reason provided'}"

        self._session.commit()
        self._session.refresh(decision)
        return decision

    def execute_decision(
        self,
        decision_id: str,
        executor: str,
    ) -> AutonomyDecision:
        """Execute an approved decision."""
        decision = self._session.get(AutonomyDecision, decision_id)
        if not decision:
            raise ValueError("Decision not found")

        if decision.decision != "approved":
            raise ValueError(f"Decision is not approved: {decision.decision}")

        # Check if approval is still valid (not expired/revoked)
        if decision.approval_id:
            approval = self._session.get(ApprovalRequest, decision.approval_id)
            if approval and approval.status != "approved":
                raise ValueError(f"Approval is not valid: {approval.status}")
            if approval and approval.expires_at and approval.expires_at < datetime.now(timezone.utc):
                raise ValueError("Approval has expired")

        # Mark as executing
        decision.execution_status = "executing"
        decision.executed_at = datetime.now(timezone.utc)
        self._session.commit()

        # In a real system, this would dispatch to the actual executor
        # For now, we'll simulate execution synchronously
        try:
            # Simulate execution (synchronous for now)
            import time
            time.sleep(0.1)  # Simulate work

            # Mark as completed
            decision.execution_status = "completed"
            decision.execution_result_json = {
                "status": "success",
                "message": "Action executed successfully",
                "executed_by": executor,
            }
            decision.completed_at = datetime.now(timezone.utc)
            decision.decision = "executed"

            # Commit resource usage
            if decision.resource_reservation_id:
                self._resource_governor.commit_resource(decision.resource_reservation_id)

        except Exception as e:
            decision.execution_status = "failed"
            decision.execution_error = str(e)
            decision.decision = "failed"
            decision.decision_reason = f"Execution failed: {str(e)}"

            # Release resources on failure
            if decision.resource_reservation_id:
                self._resource_governor.release_resource(decision.resource_reservation_id, "execution_failed")

        self._session.commit()
        self._session.refresh(decision)
        return decision

    def get_decision(self, decision_id: str) -> Optional[AutonomyDecision]:
        """Get a decision by ID."""
        return self._session.get(AutonomyDecision, decision_id)

    def list_decisions(
        self,
        project_id: str,
        status: Optional[str] = None,
        autonomy_level: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AutonomyDecision]:
        """List decisions for a project."""
        query = select(AutonomyDecision).where(
            AutonomyDecision.project_id == project_id
        )

        if status:
            query = query.where(AutonomyDecision.decision == status)
        if autonomy_level:
            query = query.where(AutonomyDecision.autonomy_level == autonomy_level)

        query = query.order_by(AutonomyDecision.created_at.desc()).limit(limit).offset(offset)
        return list(self._session.scalars(query).all())

    def expire_old_approvals(self) -> int:
        """Expire old approval requests."""
        now = datetime.now(timezone.utc)
        expired = self._session.scalars(
            select(ApprovalRequest).where(
                and_(
                    ApprovalRequest.status == "pending",
                    ApprovalRequest.expires_at < now,
                )
            )
        ).all()

        count = 0
        for approval in expired:
            approval.status = "expired"
            # Update associated decision
            decision = self._session.get(AutonomyDecision, approval.decision_id)
            if decision and decision.decision == "pending_approval":
                decision.decision = "denied"
                decision.decision_reason = "Approval expired"
                decision.approval_status = "expired"
            count += 1

        if count > 0:
            self._session.commit()

        return count

    def revoke_approval(self, approval_id: str, reason: str) -> bool:
        """Revoke an approval."""
        approval = self._session.get(ApprovalRequest, approval_id)
        if not approval or approval.status != "approved":
            return False

        approval.status = "revoked"
        approval.decision_reason = f"Revoked: {reason}"

        # Update associated decision
        decision = self._session.get(AutonomyDecision, approval.decision_id)
        if decision and decision.decision == "approved":
            decision.decision = "denied"
            decision.decision_reason = f"Approval revoked: {reason}"
            decision.approval_status = "revoked"

        self._session.commit()
        return True

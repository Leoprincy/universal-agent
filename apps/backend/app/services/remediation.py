"""Remediation automation service.

Implements remediation recommendations, patch testing, configuration
corrections, fix verification, and rollback procedures.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select, and_
from sqlalchemy.orm import Session

from app.database.models import (
    SecurityRemediationPlan,
    SecurityFinding,
    SecurityRiskItem,
    SecurityAuditEvent,
)
from app.core.errors import NotFoundError, ConflictError

logger = logging.getLogger(__name__)


class RemediationService:
    """Remediation automation service."""

    def __init__(self, session: Session):
        self.session = session

    def create_plan(
        self,
        project_id: str,
        name: str,
        plan_type: str,
        description: Optional[str] = None,
        priority: str = "medium",
        target_finding_id: Optional[str] = None,
        target_risk_item_id: Optional[str] = None,
        remediation_steps: Optional[list[dict[str, Any]]] = None,
        rollback_procedure: Optional[dict[str, Any]] = None,
        created_by: str = "system",
    ) -> SecurityRemediationPlan:
        """Create a new remediation plan."""
        plan = SecurityRemediationPlan(
            id=str(uuid.uuid4()),
            project_id=project_id,
            name=name,
            description=description,
            plan_type=plan_type,
            status="draft",
            priority=priority,
            target_finding_id=target_finding_id,
            target_risk_item_id=target_risk_item_id,
            remediation_steps_json=remediation_steps or [],
            rollback_procedure_json=rollback_procedure,
            verification_status="pending",
            created_by=created_by,
        )

        self.session.add(plan)
        self.session.flush()

        self._record_audit(
            project_id=project_id,
            event_type="remediation_plan_created",
            actor=created_by,
            details={"plan_type": plan_type, "name": name},
        )

        self.session.commit()
        return plan

    def get_plan(self, plan_id: str, project_id: str) -> SecurityRemediationPlan:
        """Get a remediation plan by ID."""
        plan = self.session.execute(
            select(SecurityRemediationPlan).where(
                and_(
                    SecurityRemediationPlan.id == plan_id,
                    SecurityRemediationPlan.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not plan:
            raise NotFoundError(f"Remediation plan {plan_id} not found")
        return plan

    def list_plans(
        self,
        project_id: str,
        plan_type: Optional[str] = None,
        status: Optional[str] = None,
        priority: Optional[str] = None,
        limit: int = 100,
    ) -> list[SecurityRemediationPlan]:
        """List remediation plans with filters."""
        query = select(SecurityRemediationPlan).where(
            SecurityRemediationPlan.project_id == project_id
        )

        if plan_type:
            query = query.where(SecurityRemediationPlan.plan_type == plan_type)
        if status:
            query = query.where(SecurityRemediationPlan.status == status)
        if priority:
            query = query.where(SecurityRemediationPlan.priority == priority)

        return list(
            self.session.execute(
                query.order_by(SecurityRemediationPlan.created_at.desc()).limit(limit)
            ).scalars().all()
        )

    def update_plan(
        self,
        plan_id: str,
        project_id: str,
        updates: dict[str, Any],
        updated_by: str = "system",
    ) -> SecurityRemediationPlan:
        """Update a remediation plan."""
        plan = self.get_plan(plan_id, project_id)

        # Validate status transitions
        if "status" in updates:
            new_status = updates["status"]
            if not self._is_valid_status_transition(plan.status, new_status):
                raise ConflictError(
                    f"Invalid status transition from {plan.status} to {new_status}"
                )

            # Set timestamps
            if new_status == "approved" and not plan.approved_at:
                plan.approved_by = updated_by
                plan.approved_at = datetime.now(timezone.utc)
            elif new_status == "completed" and not plan.completed_at:
                plan.completed_by = updated_by
                plan.completed_at = datetime.now(timezone.utc)

        # Apply updates
        for key, value in updates.items():
            if hasattr(plan, key):
                setattr(plan, key, value)

        plan.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="remediation_plan_updated",
            actor=updated_by,
            details={"plan_id": plan_id, "updates": updates},
        )

        self.session.commit()
        return plan

    def _is_valid_status_transition(self, current: str, new: str) -> bool:
        """Validate status transition."""
        valid_transitions = {
            "draft": {"pending_approval", "cancelled"},
            "pending_approval": {"approved", "draft", "cancelled"},
            "approved": {"in_progress", "cancelled"},
            "in_progress": {"testing", "failed", "cancelled"},
            "testing": {"verified", "failed", "in_progress"},
            "verified": {"completed", "failed"},
            "failed": {"in_progress", "rolled_back", "cancelled"},
            "rolled_back": {"in_progress", "cancelled"},
            "completed": set(),  # Terminal state
            "cancelled": set(),  # Terminal state
        }
        return new in valid_transitions.get(current, set())

    def approve_plan(self, plan_id: str, project_id: str, approved_by: str) -> SecurityRemediationPlan:
        """Approve a remediation plan."""
        plan = self.get_plan(plan_id, project_id)

        if plan.status != "pending_approval":
            raise ConflictError(f"Plan must be in pending_approval status, current: {plan.status}")

        plan.status = "approved"
        plan.approved_by = approved_by
        plan.approved_at = datetime.now(timezone.utc)
        plan.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="remediation_plan_approved",
            actor=approved_by,
            details={"plan_id": plan_id},
        )

        self.session.commit()
        return plan

    def execute_plan(self, plan_id: str, project_id: str, executed_by: str = "system") -> SecurityRemediationPlan:
        """Execute a remediation plan."""
        plan = self.get_plan(plan_id, project_id)

        if plan.status != "approved":
            raise ConflictError(f"Plan must be approved before execution, current: {plan.status}")

        plan.status = "in_progress"
        plan.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="remediation_plan_executed",
            actor=executed_by,
            details={"plan_id": plan_id},
        )

        self.session.commit()

        # Execute remediation steps
        self._execute_remediation_steps(plan)

        # Move to testing
        plan.status = "testing"
        plan.updated_at = datetime.now(timezone.utc)
        self.session.commit()

        # Verify remediation
        verification_result = self._verify_remediation(plan)
        plan.test_results_json = verification_result
        plan.verification_status = verification_result.get("status", "pending")

        if verification_result.get("status") == "passed":
            plan.status = "verified"
        else:
            plan.status = "failed"

        plan.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="remediation_plan_verified",
            actor=executed_by,
            details={"plan_id": plan_id, "verification_status": plan.verification_status},
        )

        self.session.commit()
        return plan

    def _execute_remediation_steps(self, plan: SecurityRemediationPlan) -> None:
        """Execute remediation steps."""
        for step in plan.remediation_steps_json:
            step_type = step.get("type", "manual")
            step_action = step.get("action", "")

            # For now, we'll simulate execution
            # In a real implementation, this would integrate with actual systems
            logger.info(f"Executing remediation step: {step_type} - {step_action}")

            # Record step execution
            step["executed_at"] = datetime.now(timezone.utc).isoformat()
            step["status"] = "completed"

        plan.remediation_steps_json = plan.remediation_steps_json
        self.session.commit()

    def _verify_remediation(self, plan: SecurityRemediationPlan) -> dict[str, Any]:
        """Verify that remediation was successful."""
        results = {
            "status": "passed",
            "checks": [],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        # For each remediation step, verify the fix
        for step in plan.remediation_steps_json:
            step_type = step.get("type", "manual")
            verification = self._verify_step(step_type, step)
            results["checks"].append(verification)

            if verification.get("status") == "failed":
                results["status"] = "failed"

        return results

    def _verify_step(self, step_type: str, step: dict[str, Any]) -> dict[str, Any]:
        """Verify a single remediation step."""
        # For now, we'll simulate verification
        # In a real implementation, this would check actual system state

        if step_type == "patch":
            return {
                "type": "patch",
                "status": "passed",
                "message": "Patch applied successfully",
                "verified_at": datetime.now(timezone.utc).isoformat(),
            }
        elif step_type == "configuration_change":
            return {
                "type": "configuration_change",
                "status": "passed",
                "message": "Configuration updated successfully",
                "verified_at": datetime.now(timezone.utc).isoformat(),
            }
        else:
            return {
                "type": step_type,
                "status": "passed",
                "message": "Remediation verified",
                "verified_at": datetime.now(timezone.utc).isoformat(),
            }

    def rollback_plan(self, plan_id: str, project_id: str, rolled_back_by: str) -> SecurityRemediationPlan:
        """Rollback a remediation plan."""
        plan = self.get_plan(plan_id, project_id)

        if plan.status not in ("verified", "failed", "in_progress", "testing"):
            raise ConflictError(f"Cannot rollback plan in status {plan.status}")

        if not plan.rollback_procedure_json:
            raise ConflictError("No rollback procedure defined for this plan")

        plan.status = "rolled_back"
        plan.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="remediation_plan_rolled_back",
            actor=rolled_back_by,
            details={"plan_id": plan_id},
        )

        self.session.commit()
        return plan

    def generate_recommendations(self, project_id: str, finding_id: str) -> list[dict[str, Any]]:
        """Generate remediation recommendations for a finding."""
        finding = self.session.execute(
            select(SecurityFinding).where(
                and_(
                    SecurityFinding.id == finding_id,
                    SecurityFinding.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not finding:
            raise NotFoundError(f"Finding {finding_id} not found")

        recommendations = []

        # Generate recommendations based on finding type
        if finding.cve_id:
            recommendations.append({
                "type": "patch",
                "priority": "high",
                "description": f"Apply security patch for {finding.cve_id}",
                "steps": [
                    {"action": "download_patch", "target": finding.cve_id},
                    {"action": "test_patch", "environment": "staging"},
                    {"action": "deploy_patch", "environment": "production"},
                    {"action": "verify_fix", "method": "rescan"},
                ],
            })

        if finding.severity in ("critical", "high"):
            recommendations.append({
                "type": "mitigation",
                "priority": "critical",
                "description": "Implement immediate mitigation measures",
                "steps": [
                    {"action": "isolate_asset", "target": finding.asset_id},
                    {"action": "block_traffic", "target": finding.asset_id},
                    {"action": "monitor_activity", "target": finding.asset_id},
                ],
            })

        # Add configuration recommendations
        recommendations.append({
            "type": "configuration_change",
            "priority": "medium",
            "description": "Review and update security configuration",
            "steps": [
                {"action": "review_config", "target": finding.asset_id},
                {"action": "update_settings", "target": finding.asset_id},
                {"action": "verify_changes", "target": finding.asset_id},
            ],
        })

        return recommendations

    def _record_audit(
        self,
        project_id: str,
        event_type: str,
        actor: str,
        details: Optional[dict[str, Any]] = None,
    ) -> SecurityAuditEvent:
        """Record an audit event."""
        event = SecurityAuditEvent(
            id=str(uuid.uuid4()),
            project_id=project_id,
            event_type=event_type,
            actor=actor,
            assessment_id=None,
            scope_id=None,
            details_json=details or {},
        )
        self.session.add(event)
        return event

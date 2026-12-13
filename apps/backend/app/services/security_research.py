"""Security research case management service.

Manages security research cases, evidence tracking, and case lifecycle.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select, and_, or_
from sqlalchemy.orm import Session

from app.database.models import (
    SecurityResearchCase,
    SecurityResearchEvidence,
    SecurityAuditEvent,
)
from app.core.errors import NotFoundError, ConflictError

logger = logging.getLogger(__name__)


class SecurityResearchService:
    """Security research case management service."""

    def __init__(self, session: Session):
        self.session = session

    def create_case(
        self,
        project_id: str,
        case_type: str,
        title: str,
        description: Optional[str] = None,
        priority: str = "medium",
        assigned_to: Optional[str] = None,
        scope_id: Optional[str] = None,
        engagement_id: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
        created_by: str = "system",
    ) -> SecurityResearchCase:
        """Create a new security research case."""
        case = SecurityResearchCase(
            id=str(uuid.uuid4()),
            project_id=project_id,
            case_type=case_type,
            title=title,
            description=description,
            status="draft",
            priority=priority,
            assigned_to=assigned_to,
            created_by=created_by,
            scope_id=scope_id,
            engagement_id=engagement_id,
            metadata_json=metadata,
        )

        self.session.add(case)
        self.session.flush()

        # Record audit event
        self._record_audit(
            project_id=project_id,
            event_type="research_case_created",
            actor=created_by,
            case_id=case.id,
            details={"case_type": case_type, "title": title},
        )

        self.session.commit()
        return case

    def get_case(self, case_id: str, project_id: str) -> SecurityResearchCase:
        """Get a research case by ID."""
        case = self.session.execute(
            select(SecurityResearchCase).where(
                and_(
                    SecurityResearchCase.id == case_id,
                    SecurityResearchCase.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not case:
            raise NotFoundError(f"Research case {case_id} not found")
        return case

    def list_cases(
        self,
        project_id: str,
        case_type: Optional[str] = None,
        status: Optional[str] = None,
        priority: Optional[str] = None,
        assigned_to: Optional[str] = None,
        limit: int = 100,
    ) -> list[SecurityResearchCase]:
        """List research cases with filters."""
        query = select(SecurityResearchCase).where(
            SecurityResearchCase.project_id == project_id
        )

        if case_type:
            query = query.where(SecurityResearchCase.case_type == case_type)
        if status:
            query = query.where(SecurityResearchCase.status == status)
        if priority:
            query = query.where(SecurityResearchCase.priority == priority)
        if assigned_to:
            query = query.where(SecurityResearchCase.assigned_to == assigned_to)

        return list(
            self.session.execute(
                query.order_by(SecurityResearchCase.created_at.desc()).limit(limit)
            ).scalars().all()
        )

    def update_case(
        self,
        case_id: str,
        project_id: str,
        updates: dict[str, Any],
        updated_by: str = "system",
    ) -> SecurityResearchCase:
        """Update a research case."""
        case = self.get_case(case_id, project_id)

        # Validate status transitions
        if "status" in updates:
            new_status = updates["status"]
            if not self._is_valid_status_transition(case.status, new_status):
                raise ConflictError(
                    f"Invalid status transition from {case.status} to {new_status}"
                )

            # Set timestamps
            if new_status == "active" and not case.started_at:
                case.started_at = datetime.now(timezone.utc)
            elif new_status in ("completed", "cancelled") and not case.completed_at:
                case.completed_at = datetime.now(timezone.utc)

        # Apply updates
        for key, value in updates.items():
            if hasattr(case, key):
                setattr(case, key, value)

        case.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="research_case_updated",
            actor=updated_by,
            case_id=case.id,
            details={"updates": updates},
        )

        self.session.commit()
        return case

    def delete_case(self, case_id: str, project_id: str, deleted_by: str = "system") -> None:
        """Delete a research case."""
        case = self.get_case(case_id, project_id)

        # Check if case has evidence
        evidence_count = self.session.execute(
            select(SecurityResearchEvidence).where(
                SecurityResearchEvidence.case_id == case_id
            )
        ).scalars().all()

        if evidence_count:
            raise ConflictError("Cannot delete case with associated evidence")

        self._record_audit(
            project_id=project_id,
            event_type="research_case_deleted",
            actor=deleted_by,
            case_id=case.id,
            details={"title": case.title},
        )

        self.session.delete(case)
        self.session.commit()

    def _is_valid_status_transition(self, current: str, new: str) -> bool:
        """Validate status transition."""
        valid_transitions = {
            "draft": {"active", "cancelled"},
            "active": {"paused", "completed", "cancelled", "blocked", "requires_review"},
            "paused": {"active", "cancelled"},
            "blocked": {"active", "cancelled"},
            "requires_review": {"active", "completed", "cancelled"},
            "completed": set(),  # Terminal state
            "cancelled": set(),  # Terminal state
        }
        return new in valid_transitions.get(current, set())

    # ── Evidence Management ────────────────────────────────────────────────

    def add_evidence(
        self,
        case_id: str,
        project_id: str,
        evidence_type: str,
        title: str,
        description: Optional[str] = None,
        content_hash: Optional[str] = None,
        source_type: str = "manual",
        source_reference: Optional[str] = None,
        confidence: str = "medium",
        metadata: Optional[dict[str, Any]] = None,
        collected_by: str = "system",
    ) -> SecurityResearchEvidence:
        """Add evidence to a research case."""
        # Verify case exists
        self.get_case(case_id, project_id)

        # Calculate content hash if not provided
        if not content_hash and description:
            content_hash = hashlib.sha256(description.encode()).hexdigest()

        evidence = SecurityResearchEvidence(
            id=str(uuid.uuid4()),
            project_id=project_id,
            case_id=case_id,
            evidence_type=evidence_type,
            title=title,
            description=description,
            content_hash=content_hash,
            source_type=source_type,
            source_reference=source_reference,
            collected_at=datetime.now(timezone.utc),
            collected_by=collected_by,
            confidence=confidence,
            validation_status="unverified",
            metadata_json=metadata,
        )

        self.session.add(evidence)
        self.session.flush()

        self._record_audit(
            project_id=project_id,
            event_type="research_evidence_added",
            actor=collected_by,
            case_id=case_id,
            details={"evidence_type": evidence_type, "title": title},
        )

        self.session.commit()
        return evidence

    def get_evidence(self, evidence_id: str, project_id: str) -> SecurityResearchEvidence:
        """Get evidence by ID."""
        evidence = self.session.execute(
            select(SecurityResearchEvidence).where(
                and_(
                    SecurityResearchEvidence.id == evidence_id,
                    SecurityResearchEvidence.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not evidence:
            raise NotFoundError(f"Evidence {evidence_id} not found")
        return evidence

    def list_evidence(
        self,
        case_id: str,
        project_id: str,
        evidence_type: Optional[str] = None,
        validation_status: Optional[str] = None,
        limit: int = 100,
    ) -> list[SecurityResearchEvidence]:
        """List evidence for a case."""
        query = select(SecurityResearchEvidence).where(
            and_(
                SecurityResearchEvidence.case_id == case_id,
                SecurityResearchEvidence.project_id == project_id,
            )
        )

        if evidence_type:
            query = query.where(SecurityResearchEvidence.evidence_type == evidence_type)
        if validation_status:
            query = query.where(SecurityResearchEvidence.validation_status == validation_status)

        return list(
            self.session.execute(
                query.order_by(SecurityResearchEvidence.collected_at.desc()).limit(limit)
            ).scalars().all()
        )

    def validate_evidence(
        self,
        evidence_id: str,
        project_id: str,
        validation_status: str,
        validated_by: str,
        notes: Optional[str] = None,
    ) -> SecurityResearchEvidence:
        """Validate or reject evidence."""
        evidence = self.get_evidence(evidence_id, project_id)

        if validation_status not in ("validated", "rejected", "superseded"):
            raise ConflictError(f"Invalid validation status: {validation_status}")

        evidence.validation_status = validation_status
        evidence.validated_by = validated_by
        evidence.validated_at = datetime.now(timezone.utc)

        if notes:
            evidence.metadata_json = evidence.metadata_json or {}
            evidence.metadata_json["validation_notes"] = notes

        self._record_audit(
            project_id=project_id,
            event_type="research_evidence_validated",
            actor=validated_by,
            case_id=evidence.case_id,
            details={"evidence_id": evidence_id, "status": validation_status},
        )

        self.session.commit()
        return evidence

    def _record_audit(
        self,
        project_id: str,
        event_type: str,
        actor: str,
        case_id: Optional[str] = None,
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
            details_json={**(details or {}), "case_id": case_id},
        )
        self.session.add(event)
        return event

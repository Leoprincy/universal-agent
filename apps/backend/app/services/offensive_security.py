"""Authorized offensive security research service.

Manages authorized security assessment engagements with strict scope
enforcement, kill-switch controls, and audit logging.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select, and_
from sqlalchemy.orm import Session

from app.database.models import (
    SecurityOffensiveEngagement,
    SecurityAuthorizationScope,
    SecurityAuditEvent,
)
from app.core.errors import NotFoundError, ConflictError

logger = logging.getLogger(__name__)


class OffensiveSecurityService:
    """Authorized offensive security research service."""

    def __init__(self, session: Session):
        self.session = session

    def create_engagement(
        self,
        project_id: str,
        scope_id: str,
        name: str,
        engagement_type: str,
        description: Optional[str] = None,
        authorization_document: Optional[str] = None,
        authorized_targets: Optional[list[dict[str, Any]]] = None,
        excluded_targets: Optional[list[str]] = None,
        permitted_activities: Optional[list[str]] = None,
        resource_limits: Optional[dict[str, Any]] = None,
        expires_at: Optional[datetime] = None,
        created_by: str = "system",
    ) -> SecurityOffensiveEngagement:
        """Create a new offensive security engagement."""
        # Verify scope exists and is active
        scope = self.session.execute(
            select(SecurityAuthorizationScope).where(
                and_(
                    SecurityAuthorizationScope.id == scope_id,
                    SecurityAuthorizationScope.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not scope:
            raise NotFoundError(f"Authorization scope {scope_id} not found")

        if scope.status != "active":
            raise ConflictError(f"Scope must be active, current status: {scope.status}")

        engagement = SecurityOffensiveEngagement(
            id=str(uuid.uuid4()),
            project_id=project_id,
            scope_id=scope_id,
            name=name,
            description=description,
            engagement_type=engagement_type,
            status="draft",
            authorization_document=authorization_document,
            authorized_targets_json=authorized_targets or [],
            excluded_targets_json=excluded_targets or [],
            permitted_activities_json=permitted_activities or [],
            resource_limits_json=resource_limits,
            kill_switch_enabled=True,  # Always start with kill switch enabled
            expires_at=expires_at,
            created_by=created_by,
        )

        self.session.add(engagement)
        self.session.flush()

        self._record_audit(
            project_id=project_id,
            event_type="offensive_engagement_created",
            actor=created_by,
            details={"engagement_type": engagement_type, "name": name, "scope_id": scope_id},
        )

        self.session.commit()
        return engagement

    def get_engagement(self, engagement_id: str, project_id: str) -> SecurityOffensiveEngagement:
        """Get an engagement by ID."""
        engagement = self.session.execute(
            select(SecurityOffensiveEngagement).where(
                and_(
                    SecurityOffensiveEngagement.id == engagement_id,
                    SecurityOffensiveEngagement.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not engagement:
            raise NotFoundError(f"Engagement {engagement_id} not found")
        return engagement

    def list_engagements(
        self,
        project_id: str,
        engagement_type: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
    ) -> list[SecurityOffensiveEngagement]:
        """List engagements with filters."""
        query = select(SecurityOffensiveEngagement).where(
            SecurityOffensiveEngagement.project_id == project_id
        )

        if engagement_type:
            query = query.where(SecurityOffensiveEngagement.engagement_type == engagement_type)
        if status:
            query = query.where(SecurityOffensiveEngagement.status == status)

        return list(
            self.session.execute(
                query.order_by(SecurityOffensiveEngagement.created_at.desc()).limit(limit)
            ).scalars().all()
        )

    def authorize_engagement(
        self, engagement_id: str, project_id: str, approved_by: str
    ) -> SecurityOffensiveEngagement:
        """Authorize an engagement for execution."""
        engagement = self.get_engagement(engagement_id, project_id)

        if engagement.status != "draft":
            raise ConflictError(f"Engagement must be in draft status, current: {engagement.status}")

        # Verify scope is still active
        scope = self.session.execute(
            select(SecurityAuthorizationScope).where(
                SecurityAuthorizationScope.id == engagement.scope_id
            )
        ).scalar_one_or_none()

        if not scope or scope.status != "active":
            raise ConflictError("Authorization scope is not active")

        engagement.status = "authorized"
        engagement.approved_by = approved_by
        engagement.approved_at = datetime.now(timezone.utc)
        engagement.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="offensive_engagement_authorized",
            actor=approved_by,
            details={"engagement_id": engagement_id},
        )

        self.session.commit()
        return engagement

    def start_engagement(
        self, engagement_id: str, project_id: str, started_by: str = "system"
    ) -> SecurityOffensiveEngagement:
        """Start an authorized engagement."""
        engagement = self.get_engagement(engagement_id, project_id)

        if engagement.status != "authorized":
            raise ConflictError(f"Engagement must be authorized, current: {engagement.status}")

        if engagement.kill_switch_enabled:
            raise ConflictError("Kill switch is enabled - cannot start engagement")

        if engagement.expires_at and engagement.expires_at <= datetime.now(timezone.utc):
            raise ConflictError("Engagement has expired")

        engagement.status = "active"
        engagement.started_at = datetime.now(timezone.utc)
        engagement.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="offensive_engagement_started",
            actor=started_by,
            details={"engagement_id": engagement_id},
        )

        self.session.commit()
        return engagement

    def pause_engagement(
        self, engagement_id: str, project_id: str, paused_by: str = "system"
    ) -> SecurityOffensiveEngagement:
        """Pause an active engagement."""
        engagement = self.get_engagement(engagement_id, project_id)

        if engagement.status != "active":
            raise ConflictError(f"Engagement must be active, current: {engagement.status}")

        engagement.status = "paused"
        engagement.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="offensive_engagement_paused",
            actor=paused_by,
            details={"engagement_id": engagement_id},
        )

        self.session.commit()
        return engagement

    def resume_engagement(
        self, engagement_id: str, project_id: str, resumed_by: str = "system"
    ) -> SecurityOffensiveEngagement:
        """Resume a paused engagement."""
        engagement = self.get_engagement(engagement_id, project_id)

        if engagement.status != "paused":
            raise ConflictError(f"Engagement must be paused, current: {engagement.status}")

        if engagement.kill_switch_enabled:
            raise ConflictError("Kill switch is enabled - cannot resume engagement")

        if engagement.expires_at and engagement.expires_at <= datetime.now(timezone.utc):
            raise ConflictError("Engagement has expired")

        engagement.status = "active"
        engagement.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="offensive_engagement_resumed",
            actor=resumed_by,
            details={"engagement_id": engagement_id},
        )

        self.session.commit()
        return engagement

    def complete_engagement(
        self, engagement_id: str, project_id: str, completed_by: str = "system"
    ) -> SecurityOffensiveEngagement:
        """Complete an engagement."""
        engagement = self.get_engagement(engagement_id, project_id)

        if engagement.status not in ("active", "paused"):
            raise ConflictError(f"Engagement must be active or paused, current: {engagement.status}")

        engagement.status = "completed"
        engagement.completed_at = datetime.now(timezone.utc)
        engagement.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="offensive_engagement_completed",
            actor=completed_by,
            details={"engagement_id": engagement_id},
        )

        self.session.commit()
        return engagement

    def terminate_engagement(
        self, engagement_id: str, project_id: str, terminated_by: str, reason: str
    ) -> SecurityOffensiveEngagement:
        """Terminate an engagement immediately."""
        engagement = self.get_engagement(engagement_id, project_id)

        engagement.status = "terminated"
        engagement.completed_at = datetime.now(timezone.utc)
        engagement.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="offensive_engagement_terminated",
            actor=terminated_by,
            details={"engagement_id": engagement_id, "reason": reason},
        )

        self.session.commit()
        return engagement

    def enable_kill_switch(
        self, engagement_id: str, project_id: str, enabled_by: str
    ) -> SecurityOffensiveEngagement:
        """Enable the kill switch for an engagement."""
        engagement = self.get_engagement(engagement_id, project_id)

        engagement.kill_switch_enabled = True
        engagement.updated_at = datetime.now(timezone.utc)

        # If engagement is active, pause it
        if engagement.status == "active":
            engagement.status = "paused"

        self._record_audit(
            project_id=project_id,
            event_type="offensive_engagement_kill_switch_enabled",
            actor=enabled_by,
            details={"engagement_id": engagement_id},
        )

        self.session.commit()
        return engagement

    def disable_kill_switch(
        self, engagement_id: str, project_id: str, disabled_by: str
    ) -> SecurityOffensiveEngagement:
        """Disable the kill switch for an engagement."""
        engagement = self.get_engagement(engagement_id, project_id)

        engagement.kill_switch_enabled = False
        engagement.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="offensive_engagement_kill_switch_disabled",
            actor=disabled_by,
            details={"engagement_id": engagement_id},
        )

        self.session.commit()
        return engagement

    def validate_target(
        self, engagement_id: str, project_id: str, target: str
    ) -> bool:
        """Validate if a target is within the engagement scope."""
        engagement = self.get_engagement(engagement_id, project_id)

        # Check if target is in excluded list
        for excluded in engagement.excluded_targets_json:
            if self._target_matches(target, excluded):
                return False

        # Check if target is in authorized list
        for authorized in engagement.authorized_targets_json:
            if self._target_matches(target, authorized):
                return True

        return False

    def _target_matches(self, target: str, pattern: Any) -> bool:
        """Check if target matches a pattern."""
        if isinstance(pattern, str):
            # Simple string matching
            return target.lower() == pattern.lower() or target.lower().endswith(pattern.lower())
        elif isinstance(pattern, dict):
            # Pattern with type and value
            pattern_type = pattern.get("type", "domain")
            pattern_value = pattern.get("value", "")

            if pattern_type == "domain":
                return target.lower().endswith(pattern_value.lower())
            elif pattern_type == "ip":
                return target == pattern_value
            elif pattern_type == "cidr":
                # CIDR matching would require ipaddress module
                return target.startswith(pattern_value)
            elif pattern_type == "url":
                return target.startswith(pattern_value)

        return False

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

"""Isolated research laboratory management service.

Manages isolated lab environments, snapshots, and controlled execution.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select, and_
from sqlalchemy.orm import Session

from app.database.models import (
    SecurityLabEnvironment,
    SecurityLabSnapshot,
    SecurityAuditEvent,
)
from app.core.errors import NotFoundError, ConflictError

logger = logging.getLogger(__name__)


class LabEnvironmentService:
    """Isolated research laboratory management service."""

    def __init__(self, session: Session):
        self.session = session

    def create_environment(
        self,
        project_id: str,
        name: str,
        environment_type: str,
        description: Optional[str] = None,
        isolation_level: str = "high",
        network_isolated: bool = True,
        has_production_credentials: bool = False,
        resource_limits: Optional[dict[str, Any]] = None,
        configuration: Optional[dict[str, Any]] = None,
        expires_at: Optional[datetime] = None,
        created_by: str = "system",
    ) -> SecurityLabEnvironment:
        """Create a new lab environment."""
        env = SecurityLabEnvironment(
            id=str(uuid.uuid4()),
            project_id=project_id,
            name=name,
            description=description,
            environment_type=environment_type,
            status="provisioning",
            isolation_level=isolation_level,
            network_isolated=network_isolated,
            has_production_credentials=has_production_credentials,
            resource_limits_json=resource_limits,
            configuration_json=configuration,
            expires_at=expires_at,
            created_by=created_by,
        )

        self.session.add(env)
        self.session.flush()

        self._record_audit(
            project_id=project_id,
            event_type="lab_environment_created",
            actor=created_by,
            details={"environment_type": environment_type, "name": name},
        )

        self.session.commit()
        return env

    def get_environment(self, env_id: str, project_id: str) -> SecurityLabEnvironment:
        """Get a lab environment by ID."""
        env = self.session.execute(
            select(SecurityLabEnvironment).where(
                and_(
                    SecurityLabEnvironment.id == env_id,
                    SecurityLabEnvironment.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not env:
            raise NotFoundError(f"Lab environment {env_id} not found")
        return env

    def list_environments(
        self,
        project_id: str,
        environment_type: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
    ) -> list[SecurityLabEnvironment]:
        """List lab environments with filters."""
        query = select(SecurityLabEnvironment).where(
            SecurityLabEnvironment.project_id == project_id
        )

        if environment_type:
            query = query.where(SecurityLabEnvironment.environment_type == environment_type)
        if status:
            query = query.where(SecurityLabEnvironment.status == status)

        return list(
            self.session.execute(
                query.order_by(SecurityLabEnvironment.created_at.desc()).limit(limit)
            ).scalars().all()
        )

    def activate_environment(self, env_id: str, project_id: str, activated_by: str = "system") -> SecurityLabEnvironment:
        """Activate a lab environment."""
        env = self.get_environment(env_id, project_id)

        if env.status not in ("provisioning", "paused", "stopped"):
            raise ConflictError(f"Cannot activate environment in status {env.status}")

        if env.expires_at and env.expires_at <= datetime.now(timezone.utc):
            raise ConflictError("Environment has expired")

        env.status = "active"
        env.last_used_at = datetime.now(timezone.utc)
        env.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="lab_environment_activated",
            actor=activated_by,
            details={"environment_id": env_id},
        )

        self.session.commit()
        return env

    def pause_environment(self, env_id: str, project_id: str, paused_by: str = "system") -> SecurityLabEnvironment:
        """Pause a lab environment."""
        env = self.get_environment(env_id, project_id)

        if env.status != "active":
            raise ConflictError(f"Environment must be active, current: {env.status}")

        env.status = "paused"
        env.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="lab_environment_paused",
            actor=paused_by,
            details={"environment_id": env_id},
        )

        self.session.commit()
        return env

    def stop_environment(self, env_id: str, project_id: str, stopped_by: str = "system") -> SecurityLabEnvironment:
        """Stop a lab environment."""
        env = self.get_environment(env_id, project_id)

        if env.status not in ("active", "paused", "provisioning"):
            raise ConflictError(f"Cannot stop environment in status {env.status}")

        env.status = "stopped"
        env.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="lab_environment_stopped",
            actor=stopped_by,
            details={"environment_id": env_id},
        )

        self.session.commit()
        return env

    def destroy_environment(self, env_id: str, project_id: str, destroyed_by: str = "system") -> SecurityLabEnvironment:
        """Destroy a lab environment."""
        env = self.get_environment(env_id, project_id)

        env.status = "destroyed"
        env.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="lab_environment_destroyed",
            actor=destroyed_by,
            details={"environment_id": env_id},
        )

        self.session.commit()
        return env

    # ── Snapshot Management ─────────────────────────────────────────────────

    def create_snapshot(
        self,
        project_id: str,
        environment_id: str,
        name: str,
        snapshot_type: str,
        description: Optional[str] = None,
        created_by: str = "system",
    ) -> SecurityLabSnapshot:
        """Create a snapshot of a lab environment."""
        # Verify environment exists and is active
        env = self.get_environment(environment_id, project_id)
        if env.status != "active":
            raise ConflictError("Environment must be active to create snapshot")

        snapshot = SecurityLabSnapshot(
            id=str(uuid.uuid4()),
            project_id=project_id,
            environment_id=environment_id,
            name=name,
            description=description,
            snapshot_type=snapshot_type,
            status="creating",
            created_by=created_by,
        )

        self.session.add(snapshot)
        self.session.flush()

        self._record_audit(
            project_id=project_id,
            event_type="lab_snapshot_created",
            actor=created_by,
            details={"environment_id": environment_id, "snapshot_type": snapshot_type},
        )

        self.session.commit()

        # Simulate snapshot creation
        self._complete_snapshot_creation(snapshot)

        return snapshot

    def _complete_snapshot_creation(self, snapshot: SecurityLabSnapshot) -> None:
        """Complete snapshot creation (simulated)."""
        # Simulate snapshot creation process
        snapshot.status = "ready"
        snapshot.size_bytes = 1024 * 1024 * 100  # 100MB simulated
        snapshot.checksum = hashlib.sha256(str(snapshot.id).encode()).hexdigest()
        snapshot.completed_at = datetime.now(timezone.utc)

        self.session.commit()

    def get_snapshot(self, snapshot_id: str, project_id: str) -> SecurityLabSnapshot:
        """Get a snapshot by ID."""
        snapshot = self.session.execute(
            select(SecurityLabSnapshot).where(
                and_(
                    SecurityLabSnapshot.id == snapshot_id,
                    SecurityLabSnapshot.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not snapshot:
            raise NotFoundError(f"Snapshot {snapshot_id} not found")
        return snapshot

    def list_snapshots(
        self,
        environment_id: str,
        project_id: str,
        snapshot_type: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
    ) -> list[SecurityLabSnapshot]:
        """List snapshots for an environment."""
        query = select(SecurityLabSnapshot).where(
            and_(
                SecurityLabSnapshot.environment_id == environment_id,
                SecurityLabSnapshot.project_id == project_id,
            )
        )

        if snapshot_type:
            query = query.where(SecurityLabSnapshot.snapshot_type == snapshot_type)
        if status:
            query = query.where(SecurityLabSnapshot.status == status)

        return list(
            self.session.execute(
                query.order_by(SecurityLabSnapshot.created_at.desc()).limit(limit)
            ).scalars().all()
        )

    def restore_snapshot(
        self, snapshot_id: str, project_id: str, restored_by: str = "system"
    ) -> SecurityLabSnapshot:
        """Restore a snapshot."""
        snapshot = self.get_snapshot(snapshot_id, project_id)

        if snapshot.status != "ready":
            raise ConflictError(f"Snapshot must be ready, current: {snapshot.status}")

        snapshot.status = "restoring"
        self.session.commit()

        # Simulate restoration process
        snapshot.status = "ready"
        snapshot.completed_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="lab_snapshot_restored",
            actor=restored_by,
            details={"snapshot_id": snapshot_id, "environment_id": snapshot.environment_id},
        )

        self.session.commit()
        return snapshot

    def delete_snapshot(self, snapshot_id: str, project_id: str, deleted_by: str = "system") -> SecurityLabSnapshot:
        """Delete a snapshot."""
        snapshot = self.get_snapshot(snapshot_id, project_id)

        snapshot.status = "deleted"
        self.session.commit()

        self._record_audit(
            project_id=project_id,
            event_type="lab_snapshot_deleted",
            actor=deleted_by,
            details={"snapshot_id": snapshot_id},
        )

        return snapshot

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

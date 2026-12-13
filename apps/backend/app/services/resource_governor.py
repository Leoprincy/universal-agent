"""Resource Governor - shared resource governance service.

Manages budgets, API consumption, rate limits, concurrency, and
resource reservations for autonomous actions.
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Any, Optional
from decimal import Decimal

from sqlalchemy import select, func, and_, or_
from sqlalchemy.orm import Session

from app.database.models import (
    AutonomyConfig,
    AutonomyDecision,
    ResourceReservation,
    Project,
)


class ResourceGovernor:
    """Resource governance for autonomous actions."""

    def __init__(self, session: Session):
        self._session = session

    def get_autonomy_config(self, project_id: str) -> Optional[AutonomyConfig]:
        """Get autonomy configuration for a project."""
        return self._session.scalar(
            select(AutonomyConfig).where(
                AutonomyConfig.project_id == project_id
            )
        )

    def create_autonomy_config(
        self,
        project_id: str,
        global_level: str = "A",
        action_levels: Optional[dict[str, str]] = None,
        action_overrides: Optional[dict[str, str]] = None,
        daily_budget_usd: Optional[float] = None,
        monthly_budget_usd: Optional[float] = None,
        max_concurrent_actions: int = 5,
        max_actions_per_hour: int = 100,
        max_execution_time_seconds: int = 3600,
        max_retries: int = 3,
        require_approval_for_external: bool = True,
        require_approval_for_financial: bool = True,
        require_approval_for_destructive: bool = True,
    ) -> AutonomyConfig:
        """Create or update autonomy configuration for a project."""
        config = self.get_autonomy_config(project_id)
        if config:
            # Update existing
            config.global_level = global_level
            config.action_levels_json = action_levels or {}
            config.action_overrides_json = action_overrides or {}
            config.daily_budget_usd = daily_budget_usd
            config.monthly_budget_usd = monthly_budget_usd
            config.max_concurrent_actions = max_concurrent_actions
            config.max_actions_per_hour = max_actions_per_hour
            config.max_execution_time_seconds = max_execution_time_seconds
            config.max_retries = max_retries
            config.require_approval_for_external = require_approval_for_external
            config.require_approval_for_financial = require_approval_for_financial
            config.require_approval_for_destructive = require_approval_for_destructive
        else:
            # Create new
            config = AutonomyConfig(
                project_id=project_id,
                global_level=global_level,
                action_levels_json=action_levels or {},
                action_overrides_json=action_overrides or {},
                daily_budget_usd=daily_budget_usd,
                monthly_budget_usd=monthly_budget_usd,
                max_concurrent_actions=max_concurrent_actions,
                max_actions_per_hour=max_actions_per_hour,
                max_execution_time_seconds=max_execution_time_seconds,
                max_retries=max_retries,
                require_approval_for_external=require_approval_for_external,
                require_approval_for_financial=require_approval_for_financial,
                require_approval_for_destructive=require_approval_for_destructive,
            )
            self._session.add(config)

        self._session.commit()
        self._session.refresh(config)
        return config

    def get_autonomy_level(
        self,
        project_id: str,
        action_type: str,
        action_category: str,
    ) -> str:
        """Determine autonomy level for an action.

        Returns the most restrictive applicable level (A < B < C).
        """
        config = self.get_autonomy_config(project_id)
        if not config:
            return "C"  # Default to most restrictive

        # Check individual action override first
        overrides = config.action_overrides_json or {}
        if action_type in overrides:
            return overrides[action_type]

        # Check action category
        action_levels = config.action_levels_json or {}
        if action_category in action_levels:
            category_level = action_levels[action_category]
            # Most restrictive wins
            return self._most_restrictive(config.global_level, category_level)

        # Fall back to global level
        return config.global_level

    def _most_restrictive(self, level1: str, level2: str) -> str:
        """Return the most restrictive autonomy level."""
        levels = {"A": 0, "B": 1, "C": 2}
        return level1 if levels.get(level1, 2) >= levels.get(level2, 2) else level2

    def check_budget(
        self,
        project_id: str,
        amount: float,
        period: str = "daily",  # daily, monthly, total
    ) -> tuple[bool, Optional[str]]:
        """Check if budget allows the specified amount.

        Returns (allowed, reason).
        """
        config = self.get_autonomy_config(project_id)
        if not config:
            return False, "no_autonomy_config"

        # Check daily budget
        if period == "daily" and config.daily_budget_usd:
            daily_spent = self._get_spent_amount(project_id, "daily")
            if daily_spent + amount > float(config.daily_budget_usd):
                return False, f"daily_budget_exceeded: {daily_spent + amount} > {config.daily_budget_usd}"

        # Check monthly budget
        if period == "monthly" and config.monthly_budget_usd:
            monthly_spent = self._get_spent_amount(project_id, "monthly")
            if monthly_spent + amount > float(config.monthly_budget_usd):
                return False, f"monthly_budget_exceeded: {monthly_spent + amount} > {config.monthly_budget_usd}"

        # Check total budget (sum of all reservations)
        total_spent = self._get_spent_amount(project_id, "total")
        if config.daily_budget_usd and total_spent + amount > float(config.daily_budget_usd) * 30:
            return False, "total_budget_exceeded"

        return True, None

    def _get_spent_amount(self, project_id: str, period: str) -> float:
        """Get total spent amount for a period."""
        now = datetime.now(timezone.utc)

        if period == "daily":
            start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        elif period == "monthly":
            start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        else:
            start = datetime.min.replace(tzinfo=timezone.utc)

        # Sum committed and reserved amounts
        result = self._session.execute(
            select(func.coalesce(func.sum(ResourceReservation.amount), 0)).where(
                and_(
                    ResourceReservation.project_id == project_id,
                    ResourceReservation.resource_type == "budget",
                    ResourceReservation.status.in_(["reserved", "committed"]),
                    ResourceReservation.created_at >= start,
                )
            )
        ).scalar()

        return float(result or 0)

    def reserve_resource(
        self,
        project_id: str,
        decision_id: str,
        resource_type: str,
        amount: float,
        unit: str,
        idempotency_key: str,
        expires_in_seconds: Optional[int] = None,
    ) -> tuple[Optional[ResourceReservation], Optional[str]]:
        """Reserve a resource for an action.

        Returns (reservation, error).
        """
        # Check for existing reservation (idempotency)
        existing = self._session.scalar(
            select(ResourceReservation).where(
                ResourceReservation.idempotency_key == idempotency_key
            )
        )
        if existing:
            return existing, None

        # Check resource limits based on type
        if resource_type == "budget":
            allowed, reason = self.check_budget(project_id, amount)
            if not allowed:
                return None, reason

        elif resource_type == "concurrent_slots":
            config = self.get_autonomy_config(project_id)
            if config:
                current = self._get_current_concurrent(project_id)
                if current + amount > config.max_concurrent_actions:
                    return None, f"concurrent_limit_exceeded: {current + amount} > {config.max_concurrent_actions}"

        elif resource_type == "rate_limit":
            config = self.get_autonomy_config(project_id)
            if config:
                current = self._get_actions_last_hour(project_id)
                if current + amount > config.max_actions_per_hour:
                    return None, f"rate_limit_exceeded: {current + amount} > {config.max_actions_per_hour}"

        # Create reservation
        expires_at = None
        if expires_in_seconds:
            expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in_seconds)

        reservation = ResourceReservation(
            project_id=project_id,
            decision_id=decision_id,
            resource_type=resource_type,
            amount=amount,
            unit=unit,
            status="reserved",
            idempotency_key=idempotency_key,
            expires_at=expires_at,
        )
        self._session.add(reservation)
        self._session.commit()
        self._session.refresh(reservation)
        return reservation, None

    def _get_current_concurrent(self, project_id: str) -> int:
        """Get current number of concurrent actions."""
        result = self._session.execute(
            select(func.count(ResourceReservation.id)).where(
                and_(
                    ResourceReservation.project_id == project_id,
                    ResourceReservation.resource_type == "concurrent_slots",
                    ResourceReservation.status == "reserved",
                )
            )
        ).scalar()
        return int(result or 0)

    def _get_actions_last_hour(self, project_id: str) -> int:
        """Get number of actions in the last hour."""
        one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
        result = self._session.execute(
            select(func.count(AutonomyDecision.id)).where(
                and_(
                    AutonomyDecision.project_id == project_id,
                    AutonomyDecision.created_at >= one_hour_ago,
                    AutonomyDecision.decision.in_(["approved", "executed"]),
                )
            )
        ).scalar()
        return int(result or 0)

    def release_resource(
        self,
        reservation_id: str,
        reason: str = "released",
    ) -> bool:
        """Release a resource reservation."""
        reservation = self._session.get(ResourceReservation, reservation_id)
        if not reservation or reservation.status != "reserved":
            return False

        reservation.status = "released"
        reservation.released_at = datetime.now(timezone.utc)
        self._session.commit()
        return True

    def commit_resource(
        self,
        reservation_id: str,
        actual_amount: Optional[float] = None,
    ) -> bool:
        """Commit a resource reservation (mark as used)."""
        reservation = self._session.get(ResourceReservation, reservation_id)
        if not reservation or reservation.status != "reserved":
            return False

        reservation.status = "committed"
        if actual_amount is not None:
            reservation.amount = actual_amount
        self._session.commit()
        return True

    def expire_old_reservations(self) -> int:
        """Expire old reservations that have passed their expiration time."""
        now = datetime.now(timezone.utc)
        expired = self._session.scalars(
            select(ResourceReservation).where(
                and_(
                    ResourceReservation.status == "reserved",
                    ResourceReservation.expires_at < now,
                )
            )
        ).all()

        count = 0
        for reservation in expired:
            reservation.status = "expired"
            reservation.released_at = now
            count += 1

        if count > 0:
            self._session.commit()

        return count

    def get_resource_status(self, project_id: str) -> dict[str, Any]:
        """Get current resource status for a project."""
        config = self.get_autonomy_config(project_id)

        # Get all reservations by type and status
        reservations = self._session.scalars(
            select(ResourceReservation).where(
                ResourceReservation.project_id == project_id
            )
        ).all()

        by_type = {}
        for res in reservations:
            if res.resource_type not in by_type:
                by_type[res.resource_type] = {}
            if res.status not in by_type[res.resource_type]:
                by_type[res.resource_type][res.status] = 0
            by_type[res.resource_type][res.status] += float(res.amount)

        return {
            "project_id": project_id,
            "config": {
                "global_level": config.global_level if config else None,
                "daily_budget_usd": float(config.daily_budget_usd) if config and config.daily_budget_usd else None,
                "monthly_budget_usd": float(config.monthly_budget_usd) if config and config.monthly_budget_usd else None,
                "max_concurrent_actions": config.max_concurrent_actions if config else None,
                "max_actions_per_hour": config.max_actions_per_hour if config else None,
                "max_execution_time_seconds": config.max_execution_time_seconds if config else None,
                "max_retries": config.max_retries if config else None,
            },
            "reservations": by_type,
            "current_concurrent": self._get_current_concurrent(project_id),
            "actions_last_hour": self._get_actions_last_hour(project_id),
            "daily_spent": self._get_spent_amount(project_id, "daily"),
            "monthly_spent": self._get_spent_amount(project_id, "monthly"),
        }

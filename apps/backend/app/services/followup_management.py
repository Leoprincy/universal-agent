"""Follow-up management service for autonomous sales agent.

Implements state-driven follow-up scheduling with stop conditions
and recovery mechanisms.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select, func, and_
from sqlalchemy.orm import Session

from app.database.models import (
    FollowUpSchedule,
    Prospect,
    CrmContact,
    CrmInteraction,
    CrmConversion,
    SalesMessage,
)
from app.core.errors import NotFoundError, UnprocessableEntityError as ValidationError

logger = logging.getLogger(__name__)


class FollowUpManagementService:
    """Follow-up management service with state-driven scheduling."""

    def __init__(self, session: Session):
        self.session = session

    def schedule_followup(
        self,
        project_id: str,
        prospect_id: str,
        followup_type: str,
        scheduled_at: datetime,
        contact_id: Optional[str] = None,
        timezone_str: str = "UTC",
        max_attempts: int = 3,
    ) -> FollowUpSchedule:
        """Schedule a follow-up for a prospect."""
        # Check if prospect exists
        prospect = self.session.execute(
            select(Prospect).where(
                Prospect.id == prospect_id,
                Prospect.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not prospect:
            raise NotFoundError("Prospect not found")

        # Check for existing pending follow-ups
        existing = self.session.execute(
            select(FollowUpSchedule).where(
                FollowUpSchedule.project_id == project_id,
                FollowUpSchedule.prospect_id == prospect_id,
                FollowUpSchedule.status.in_(["scheduled", "pending"]),
            )
        ).scalars().all()

        if existing:
            raise ValidationError("Prospect already has pending follow-ups")

        # Check stop conditions
        stop_conditions = self._check_stop_conditions(project_id, prospect_id)
        if stop_conditions:
            raise ValidationError(f"Cannot schedule follow-up: {', '.join(stop_conditions)}")

        followup = FollowUpSchedule(
            project_id=project_id,
            prospect_id=prospect_id,
            contact_id=contact_id,
            followup_type=followup_type,
            scheduled_at=scheduled_at,
            timezone=timezone_str,
            status="scheduled",
            max_attempts=max_attempts,
        )

        self.session.add(followup)
        self.session.commit()
        self.session.refresh(followup)

        return followup

    def process_due_followups(self, project_id: str) -> dict[str, Any]:
        """Process all due follow-ups for a project."""
        now = datetime.now(timezone.utc)

        # Get due follow-ups
        due_followups = self.session.execute(
            select(FollowUpSchedule).where(
                FollowUpSchedule.project_id == project_id,
                FollowUpSchedule.status.in_(["scheduled", "pending"]),
                FollowUpSchedule.scheduled_at <= now,
            )
        ).scalars().all()

        results = {
            "processed": 0,
            "sent": 0,
            "stopped": 0,
            "failed": 0,
            "skipped": 0,
            "errors": [],
        }

        for followup in due_followups:
            try:
                result = self._process_followup(followup)
                results["processed"] += 1

                if result["status"] == "sent":
                    results["sent"] += 1
                elif result["status"] == "stopped":
                    results["stopped"] += 1
                elif result["status"] == "failed":
                    results["failed"] += 1
                else:
                    results["skipped"] += 1

            except Exception as e:
                results["errors"].append({
                    "followup_id": followup.id,
                    "error": str(e),
                })
                results["failed"] += 1

        return results

    def _process_followup(self, followup: FollowUpSchedule) -> dict[str, Any]:
        """Process a single follow-up."""
        # Check stop conditions
        stop_conditions = self._check_stop_conditions(
            followup.project_id, followup.prospect_id
        )

        if stop_conditions:
            followup.status = "stopped"
            followup.stop_conditions_met = stop_conditions
            followup.stop_reason = f"Stop conditions met: {', '.join(stop_conditions)}"
            followup.updated_at = datetime.now(timezone.utc)
            self.session.commit()
            self.session.refresh(followup)
            return {"status": "stopped", "reason": followup.stop_reason}

        # Check attempt count
        if followup.attempt_count >= followup.max_attempts:
            followup.status = "failed"
            followup.stop_reason = "Max attempts reached"
            followup.updated_at = datetime.now(timezone.utc)
            self.session.commit()
            self.session.refresh(followup)
            return {"status": "failed", "reason": "Max attempts reached"}

        # Check if prospect is still eligible
        eligibility = self._check_eligibility(followup.project_id, followup.prospect_id)
        if not eligibility["eligible"]:
            followup.status = "stopped"
            followup.stop_reason = eligibility["reason"]
            followup.updated_at = datetime.now(timezone.utc)
            self.session.commit()
            self.session.refresh(followup)
            return {"status": "stopped", "reason": eligibility["reason"]}

        # Mark as pending (ready to send)
        followup.status = "pending"
        followup.attempt_count += 1
        followup.last_attempt_at = datetime.now(timezone.utc)
        followup.updated_at = datetime.now(timezone.utc)
        self.session.commit()
        self.session.refresh(followup)

        # In a real system, this would trigger actual message sending
        # For now, we mark as sent and schedule next follow-up if needed
        followup.status = "sent"
        followup.updated_at = datetime.now(timezone.utc)
        self.session.commit()
        self.session.refresh(followup)

        # Schedule next follow-up if needed
        if followup.attempt_count < followup.max_attempts:
            self._schedule_next_followup(followup)

        return {"status": "sent", "followup_id": followup.id}

    def _check_stop_conditions(
        self, project_id: str, prospect_id: str
    ) -> list[str]:
        """Check mandatory stop conditions for follow-ups."""
        stop_conditions = []

        # Check for unsubscribe/opt-out
        contact = self.session.execute(
            select(CrmContact).where(
                CrmContact.project_id == project_id,
                CrmContact.prospect_id == prospect_id,
            )
        ).scalar_one_or_none()

        if contact:
            # Check metadata for unsubscribe flags
            metadata = contact.metadata_json or {}
            if metadata.get("unsubscribed") or metadata.get("opted_out"):
                stop_conditions.append("unsubscribed")
            if metadata.get("do_not_contact"):
                stop_conditions.append("do_not_contact")

        # Check for explicit refusal in interactions
        interactions = self.session.execute(
            select(CrmInteraction).where(
                CrmInteraction.project_id == project_id,
                CrmInteraction.prospect_id == prospect_id,
                CrmInteraction.direction == "inbound",
            )
        ).scalars().all()

        refusal_keywords = ["unsubscribe", "stop", "remove me", "do not contact", "opt out"]
        for interaction in interactions:
            summary = (interaction.summary or "").lower()
            if any(keyword in summary for keyword in refusal_keywords):
                stop_conditions.append("explicit_refusal")
                break

        # Check for conversion
        conversions = self.session.execute(
            select(CrmConversion).where(
                CrmConversion.project_id == project_id,
                CrmConversion.prospect_id == prospect_id,
                CrmConversion.outcome == "converted",
            )
        ).scalars().all()

        if conversions:
            stop_conditions.append("converted")

        # Check for invalid contact
        if contact and not contact.email:
            stop_conditions.append("invalid_contact")

        # Check prospect lifecycle status
        prospect = self.session.execute(
            select(Prospect).where(
                Prospect.id == prospect_id,
                Prospect.project_id == project_id,
            )
        ).scalar_one_or_none()

        if prospect:
            if prospect.lifecycle_status in ("converted", "lost"):
                stop_conditions.append(f"lifecycle_{prospect.lifecycle_status}")

        return stop_conditions

    def _check_eligibility(
        self, project_id: str, prospect_id: str
    ) -> dict[str, Any]:
        """Check if prospect is eligible for follow-up."""
        prospect = self.session.execute(
            select(Prospect).where(
                Prospect.id == prospect_id,
                Prospect.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not prospect:
            return {"eligible": False, "reason": "prospect_not_found"}

        # Check lifecycle status
        eligible_stages = ["new", "qualified", "contacted", "engaged"]
        if prospect.lifecycle_status not in eligible_stages:
            return {
                "eligible": False,
                "reason": f"lifecycle_{prospect.lifecycle_status}",
            }

        # Check qualification status
        if prospect.qualification_status in ("disqualified", "archived"):
            return {
                "eligible": False,
                "reason": f"qualification_{prospect.qualification_status}",
            }

        # Check for recent interactions
        latest_interaction = self.session.execute(
            select(CrmInteraction)
            .where(
                CrmInteraction.project_id == project_id,
                CrmInteraction.prospect_id == prospect_id,
            )
            .order_by(CrmInteraction.occurred_at.desc())
        ).scalar_one_or_none()

        if latest_interaction:
            days_since = (datetime.now(timezone.utc) - latest_interaction.occurred_at).days
            if days_since > 180:  # 6 months
                return {
                    "eligible": False,
                    "reason": "no_recent_interaction",
                }

        return {"eligible": True, "reason": None}

    def _schedule_next_followup(self, current_followup: FollowUpSchedule) -> None:
        """Schedule the next follow-up based on engagement."""
        # Calculate next scheduled time based on attempt count
        base_delay = timedelta(days=3)  # Start with 3 days

        # Adjust based on attempt count
        if current_followup.attempt_count == 1:
            delay = timedelta(days=3)
        elif current_followup.attempt_count == 2:
            delay = timedelta(days=7)
        else:
            delay = timedelta(days=14)

        next_scheduled = datetime.now(timezone.utc) + delay

        # Create next follow-up
        next_followup = FollowUpSchedule(
            project_id=current_followup.project_id,
            prospect_id=current_followup.prospect_id,
            contact_id=current_followup.contact_id,
            followup_type=current_followup.followup_type,
            scheduled_at=next_scheduled,
            timezone=current_followup.timezone,
            status="scheduled",
            max_attempts=current_followup.max_attempts,
        )

        self.session.add(next_followup)
        self.session.commit()

    def cancel_followup(
        self, project_id: str, followup_id: str, reason: str
    ) -> FollowUpSchedule:
        """Cancel a scheduled follow-up."""
        followup = self.session.execute(
            select(FollowUpSchedule).where(
                FollowUpSchedule.id == followup_id,
                FollowUpSchedule.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not followup:
            raise NotFoundError("Follow-up not found")

        followup.status = "cancelled"
        followup.stop_reason = reason
        followup.updated_at = datetime.now(timezone.utc)

        self.session.commit()
        self.session.refresh(followup)

        return followup

    def get_followup(
        self, project_id: str, followup_id: str
    ) -> FollowUpSchedule:
        """Get a follow-up by ID."""
        followup = self.session.execute(
            select(FollowUpSchedule).where(
                FollowUpSchedule.id == followup_id,
                FollowUpSchedule.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not followup:
            raise NotFoundError("Follow-up not found")

        return followup

    def list_followups(
        self,
        project_id: str,
        prospect_id: Optional[str] = None,
        status: Optional[str] = None,
        followup_type: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[FollowUpSchedule], int]:
        """List follow-ups with filters."""
        stmt = select(FollowUpSchedule).where(
            FollowUpSchedule.project_id == project_id
        )
        count_stmt = select(func.count(FollowUpSchedule.id)).where(
            FollowUpSchedule.project_id == project_id
        )

        if prospect_id:
            stmt = stmt.where(FollowUpSchedule.prospect_id == prospect_id)
            count_stmt = count_stmt.where(FollowUpSchedule.prospect_id == prospect_id)
        if status:
            stmt = stmt.where(FollowUpSchedule.status == status)
            count_stmt = count_stmt.where(FollowUpSchedule.status == status)
        if followup_type:
            stmt = stmt.where(FollowUpSchedule.followup_type == followup_type)
            count_stmt = count_stmt.where(FollowUpSchedule.followup_type == followup_type)

        total = self.session.execute(count_stmt).scalar() or 0
        followups = self.session.execute(
            stmt.order_by(FollowUpSchedule.scheduled_at.asc())
            .limit(limit)
            .offset(offset)
        ).scalars().all()

        return followups, total

    def get_followup_stats(
        self, project_id: str
    ) -> dict[str, Any]:
        """Get follow-up statistics for a project."""
        # Get all follow-ups
        followups = self.session.execute(
            select(FollowUpSchedule).where(
                FollowUpSchedule.project_id == project_id
            )
        ).scalars().all()

        stats = {
            "total": len(followups),
            "scheduled": 0,
            "pending": 0,
            "sent": 0,
            "stopped": 0,
            "failed": 0,
            "cancelled": 0,
            "by_type": {},
        }

        for followup in followups:
            stats[followup.status] = stats.get(followup.status, 0) + 1

            if followup.followup_type not in stats["by_type"]:
                stats["by_type"][followup.followup_type] = 0
            stats["by_type"][followup.followup_type] += 1

        return stats

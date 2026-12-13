"""Sales outcome service for learning system integration.

Tracks sales outcomes and integrates with UGA's learning system.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.database.models import (
    SalesOutcome,
    Prospect,
    CrmContact,
    Campaign,
    SalesMessage,
    LearningRecord,
)
from app.core.errors import NotFoundError

logger = logging.getLogger(__name__)


class SalesOutcomeService:
    """Sales outcome tracking and learning integration service."""

    def __init__(self, session: Session):
        self.session = session

    def record_outcome(
        self,
        project_id: str,
        prospect_id: str,
        outcome_type: str,
        outcome_value: Optional[float] = None,
        outcome_details: Optional[dict[str, Any]] = None,
        contact_id: Optional[str] = None,
        campaign_id: Optional[str] = None,
        message_id: Optional[str] = None,
        attributed_to: Optional[str] = None,
        attribution_confidence: Optional[float] = None,
    ) -> SalesOutcome:
        """Record a sales outcome."""
        # Validate prospect exists
        prospect = self.session.execute(
            select(Prospect).where(
                Prospect.id == prospect_id,
                Prospect.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not prospect:
            raise NotFoundError("Prospect not found")

        # Create outcome record
        outcome = SalesOutcome(
            project_id=project_id,
            prospect_id=prospect_id,
            contact_id=contact_id,
            campaign_id=campaign_id,
            message_id=message_id,
            outcome_type=outcome_type,
            outcome_value=Decimal(str(outcome_value)) if outcome_value else None,
            outcome_details=outcome_details,
            attributed_to=attributed_to,
            attribution_confidence=Decimal(str(attribution_confidence)) if attribution_confidence else None,
            occurred_at=datetime.now(timezone.utc),
        )

        self.session.add(outcome)
        self.session.commit()
        self.session.refresh(outcome)

        # Create learning record for significant outcomes
        if outcome_type in ("conversion", "lost", "meeting_booked"):
            self._create_learning_record(outcome, prospect)

        return outcome

    def _create_learning_record(self, outcome: SalesOutcome, prospect: Prospect) -> None:
        """Create a learning record for a significant outcome."""
        try:
            learning_record = LearningRecord(
                project_id=outcome.project_id,
                category="sales_outcome",
                title=f"Sales {outcome.outcome_type}: {prospect.name}",
                insight=f"Outcome: {outcome.outcome_type}. "
                       f"Value: {outcome.outcome_value}. "
                       f"Details: {outcome.outcome_details}",
                evidence_json=[{
                    "type": "sales_outcome",
                    "outcome_id": outcome.id,
                    "prospect_id": outcome.prospect_id,
                    "outcome_type": outcome.outcome_type,
                    "outcome_value": float(outcome.outcome_value) if outcome.outcome_value else None,
                }],
                status="validated",
            )

            self.session.add(learning_record)
            self.session.commit()
            self.session.refresh(learning_record)

            # Link learning record to outcome
            outcome.learning_record_id = learning_record.id
            self.session.commit()

        except Exception as e:
            logger.warning(f"Failed to create learning record: {e}")

    def get_outcome(self, project_id: str, outcome_id: str) -> SalesOutcome:
        """Get a sales outcome by ID."""
        outcome = self.session.execute(
            select(SalesOutcome).where(
                SalesOutcome.id == outcome_id,
                SalesOutcome.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not outcome:
            raise NotFoundError("Outcome not found")

        return outcome

    def list_outcomes(
        self,
        project_id: str,
        prospect_id: Optional[str] = None,
        outcome_type: Optional[str] = None,
        campaign_id: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[SalesOutcome], int]:
        """List sales outcomes with filters."""
        stmt = select(SalesOutcome).where(SalesOutcome.project_id == project_id)
        count_stmt = select(func.count(SalesOutcome.id)).where(
            SalesOutcome.project_id == project_id
        )

        if prospect_id:
            stmt = stmt.where(SalesOutcome.prospect_id == prospect_id)
            count_stmt = count_stmt.where(SalesOutcome.prospect_id == prospect_id)
        if outcome_type:
            stmt = stmt.where(SalesOutcome.outcome_type == outcome_type)
            count_stmt = count_stmt.where(SalesOutcome.outcome_type == outcome_type)
        if campaign_id:
            stmt = stmt.where(SalesOutcome.campaign_id == campaign_id)
            count_stmt = count_stmt.where(SalesOutcome.campaign_id == campaign_id)

        total = self.session.execute(count_stmt).scalar() or 0
        outcomes = self.session.execute(
            stmt.order_by(SalesOutcome.occurred_at.desc())
            .limit(limit)
            .offset(offset)
        ).scalars().all()

        return outcomes, total

    def get_outcome_stats(
        self, project_id: str, days: Optional[int] = None
    ) -> dict[str, Any]:
        """Get sales outcome statistics."""
        from datetime import timedelta

        stmt = select(SalesOutcome).where(SalesOutcome.project_id == project_id)

        if days:
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            stmt = stmt.where(SalesOutcome.occurred_at >= cutoff)

        outcomes = self.session.execute(stmt).scalars().all()

        stats = {
            "total": len(outcomes),
            "by_type": {},
            "total_value": 0,
            "conversion_rate": 0,
            "avg_deal_size": 0,
        }

        conversions = 0
        total_value = Decimal("0")

        for outcome in outcomes:
            stats["by_type"][outcome.outcome_type] = stats["by_type"].get(outcome.outcome_type, 0) + 1

            if outcome.outcome_value:
                total_value += outcome.outcome_value

            if outcome.outcome_type == "conversion":
                conversions += 1

        stats["total_value"] = float(total_value)

        if conversions > 0:
            stats["avg_deal_size"] = float(total_value / conversions)

        # Calculate conversion rate (conversions / total prospects)
        total_prospects = self.session.execute(
            select(func.count(Prospect.id)).where(Prospect.project_id == project_id)
        ).scalar() or 1

        stats["conversion_rate"] = conversions / total_prospects

        return stats

    def get_learning_insights(
        self, project_id: str, limit: int = 10
    ) -> list[dict[str, Any]]:
        """Get learning insights from sales outcomes."""
        # Get learning records related to sales outcomes
        learning_records = self.session.execute(
            select(LearningRecord).where(
                LearningRecord.project_id == project_id,
                LearningRecord.category == "sales_outcome",
            ).order_by(LearningRecord.created_at.desc()).limit(limit)
        ).scalars().all()

        insights = []
        for record in learning_records:
            insights.append({
                "id": record.id,
                "title": record.title,
                "insight": record.insight,
                "status": record.status,
                "created_at": record.created_at,
                "evidence": record.evidence_json,
            })

        return insights

    def analyze_outcome_patterns(
        self, project_id: str, days: int = 90
    ) -> dict[str, Any]:
        """Analyze patterns in sales outcomes."""
        from datetime import timedelta

        cutoff = datetime.now(timezone.utc) - timedelta(days=days)

        outcomes = self.session.execute(
            select(SalesOutcome).where(
                SalesOutcome.project_id == project_id,
                SalesOutcome.occurred_at >= cutoff,
            )
        ).scalars().all()

        if not outcomes:
            return {"message": "No outcomes in the specified period"}

        # Analyze by outcome type
        type_analysis = {}
        for outcome in outcomes:
            if outcome.outcome_type not in type_analysis:
                type_analysis[outcome.outcome_type] = {
                    "count": 0,
                    "total_value": Decimal("0"),
                    "avg_value": Decimal("0"),
                }

            type_analysis[outcome.outcome_type]["count"] += 1
            if outcome.outcome_value:
                type_analysis[outcome.outcome_type]["total_value"] += outcome.outcome_value

        # Calculate averages
        for outcome_type, data in type_analysis.items():
            if data["count"] > 0:
                data["avg_value"] = data["total_value"] / data["count"]

        # Analyze by campaign
        campaign_analysis = {}
        for outcome in outcomes:
            if outcome.campaign_id:
                if outcome.campaign_id not in campaign_analysis:
                    campaign_analysis[outcome.campaign_id] = {
                        "count": 0,
                        "conversions": 0,
                        "total_value": Decimal("0"),
                    }

                campaign_analysis[outcome.campaign_id]["count"] += 1
                if outcome.outcome_type == "conversion":
                    campaign_analysis[outcome.campaign_id]["conversions"] += 1
                if outcome.outcome_value:
                    campaign_analysis[outcome.campaign_id]["total_value"] += outcome.outcome_value

        return {
            "period_days": days,
            "total_outcomes": len(outcomes),
            "type_analysis": {
                k: {
                    "count": v["count"],
                    "total_value": float(v["total_value"]),
                    "avg_value": float(v["avg_value"]),
                }
                for k, v in type_analysis.items()
            },
            "campaign_analysis": {
                k: {
                    "count": v["count"],
                    "conversions": v["conversions"],
                    "conversion_rate": v["conversions"] / v["count"] if v["count"] > 0 else 0,
                    "total_value": float(v["total_value"]),
                }
                for k, v in campaign_analysis.items()
            },
        }

    def link_outcome_to_learning(
        self, project_id: str, outcome_id: str, learning_record_id: str
    ) -> SalesOutcome:
        """Link a sales outcome to a learning record."""
        outcome = self.get_outcome(project_id, outcome_id)

        # Validate learning record exists
        learning_record = self.session.execute(
            select(LearningRecord).where(
                LearningRecord.id == learning_record_id,
                LearningRecord.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not learning_record:
            raise NotFoundError("Learning record not found")

        outcome.learning_record_id = learning_record_id
        self.session.commit()
        self.session.refresh(outcome)

        return outcome

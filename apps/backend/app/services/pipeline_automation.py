"""Pipeline automation service for autonomous sales agent.

Implements evidence-based pipeline stage management with next-best-action
recommendations and stalled-lead detection.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import select, func, and_
from sqlalchemy.orm import Session

from app.database.models import (
    PipelineStage,
    Prospect,
    LeadScore,
    CrmInteraction,
    CrmConversion,
    SalesMessage,
    FollowUpSchedule,
)
from app.core.errors import NotFoundError, UnprocessableEntityError as ValidationError

logger = logging.getLogger(__name__)


class PipelineAutomationService:
    """Pipeline automation service with evidence-based stage management."""

    def __init__(self, session: Session):
        self.session = session

    # Pipeline stages mapping to CRM lifecycle
    STAGE_MAPPING = {
        "new": "qualification",
        "qualified": "contacted",
        "contacted": "engaged",
        "engaged": "opportunity",
        "converted": "converted",
        "lost": "lost",
    }

    def update_pipeline_stage(
        self,
        project_id: str,
        prospect_id: str,
        new_stage: str,
        evidence: Optional[dict[str, Any]] = None,
    ) -> PipelineStage:
        """Update a prospect's pipeline stage."""
        valid_stages = {
            "qualification", "contacted", "engaged", "opportunity",
            "negotiation", "converted", "lost", "reopened",
        }
        if new_stage not in valid_stages:
            raise ValueError(
                f"Invalid pipeline stage '{new_stage}'. "
                f"Valid: {sorted(valid_stages)}")
        # Get or create pipeline stage record
        stage = self.session.execute(
            select(PipelineStage).where(
                PipelineStage.project_id == project_id,
                PipelineStage.prospect_id == prospect_id,
            )
        ).scalar_one_or_none()

        if not stage:
            stage = PipelineStage(
                project_id=project_id,
                prospect_id=prospect_id,
                current_stage=new_stage,
                confidence=Decimal("0.5"),
            )
            self.session.add(stage)
        else:
            stage.previous_stage = stage.current_stage
            stage.current_stage = new_stage
            stage.stage_entered_at = datetime.now(timezone.utc)

        # Update evidence and confidence
        if evidence:
            stage.evidence_json = evidence
        stage.confidence = self._calculate_stage_confidence(project_id, prospect_id, new_stage)

        # Generate recommendations
        stage.next_best_action = self._recommend_next_action(project_id, prospect_id, new_stage)
        stage.stalled_reason = self._detect_stalled_lead(project_id, prospect_id, new_stage)

        # Calculate metrics
        stage.time_in_stage_hours = self._calculate_time_in_stage(stage)
        stage.conversion_probability = self._estimate_conversion_probability(project_id, prospect_id)
        stage.churn_risk = self._calculate_churn_risk(project_id, prospect_id)

        stage.updated_at = datetime.now(timezone.utc)
        self.session.commit()
        self.session.refresh(stage)

        return stage

    def get_pipeline_stage(
        self, project_id: str, prospect_id: str
    ) -> Optional[PipelineStage]:
        """Get a prospect's pipeline stage."""
        return self.session.execute(
            select(PipelineStage).where(
                PipelineStage.project_id == project_id,
                PipelineStage.prospect_id == prospect_id,
            )
        ).scalar_one_or_none()

    def list_pipeline_stages(
        self,
        project_id: str,
        stage: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[PipelineStage], int]:
        """List pipeline stages with filters."""
        stmt = select(PipelineStage).where(PipelineStage.project_id == project_id)
        count_stmt = select(func.count(PipelineStage.id)).where(
            PipelineStage.project_id == project_id
        )

        if stage:
            stmt = stmt.where(PipelineStage.current_stage == stage)
            count_stmt = count_stmt.where(PipelineStage.current_stage == stage)

        total = self.session.execute(count_stmt).scalar() or 0
        stages = self.session.execute(
            stmt.order_by(PipelineStage.stage_entered_at.desc())
            .limit(limit)
            .offset(offset)
        ).scalars().all()

        return stages, total

    def get_pipeline_summary(
        self, project_id: str
    ) -> dict[str, Any]:
        """Get pipeline summary statistics."""
        stages = self.session.execute(
            select(PipelineStage).where(PipelineStage.project_id == project_id)
        ).scalars().all()

        summary = {
            "total_prospects": len(stages),
            "by_stage": {},
            "avg_time_in_stage": {},
            "stalled_leads": 0,
            "high_conversion_probability": 0,
            "high_churn_risk": 0,
        }

        for stage in stages:
            # Count by stage
            summary["by_stage"][stage.current_stage] = summary["by_stage"].get(stage.current_stage, 0) + 1

            # Track stalled leads
            if stage.stalled_reason:
                summary["stalled_leads"] += 1

            # Track high conversion probability
            if stage.conversion_probability and stage.conversion_probability > Decimal("0.7"):
                summary["high_conversion_probability"] += 1

            # Track high churn risk
            if stage.churn_risk and stage.churn_risk > Decimal("0.7"):
                summary["high_churn_risk"] += 1

        return summary

    def _calculate_stage_confidence(
        self, project_id: str, prospect_id: str, stage: str
    ) -> Decimal:
        """Calculate confidence for a pipeline stage."""
        confidence = Decimal("0.5")

        # Get lead score if available
        lead_score = self.session.execute(
            select(LeadScore).where(
                LeadScore.project_id == project_id,
                LeadScore.prospect_id == prospect_id,
            ).order_by(LeadScore.scored_at.desc())
        ).scalar_one_or_none()

        if lead_score:
            # Adjust confidence based on lead score
            score = float(lead_score.overall_score)
            if score >= 80:
                confidence += Decimal("0.3")
            elif score >= 60:
                confidence += Decimal("0.2")
            elif score >= 40:
                confidence += Decimal("0.1")

        # Check for recent interactions
        recent_interactions = self.session.execute(
            select(func.count(CrmInteraction.id)).where(
                CrmInteraction.project_id == project_id,
                CrmInteraction.prospect_id == prospect_id,
                CrmInteraction.occurred_at >= datetime.now(timezone.utc) - timedelta(days=30),
            )
        ).scalar() or 0

        if recent_interactions > 0:
            confidence += Decimal("0.1")

        # Check for conversions
        conversions = self.session.execute(
            select(CrmConversion).where(
                CrmConversion.project_id == project_id,
                CrmConversion.prospect_id == prospect_id,
            )
        ).scalars().all()

        if conversions:
            confidence += Decimal("0.2")

        return min(confidence, Decimal("0.99"))

    def _recommend_next_action(
        self, project_id: str, prospect_id: str, stage: str
    ) -> str:
        """Recommend next best action based on stage."""
        recommendations = {
            "qualification": "Qualify lead and gather more information",
            "contacted": "Follow up on initial outreach",
            "engaged": "Schedule discovery call or demo",
            "opportunity": "Prepare proposal or pricing",
            "negotiation": "Address objections and finalize terms",
            "converted": "Onboard customer and ensure success",
            "lost": "Analyze loss reason and consider re-engagement",
            "reopened": "Re-engage with new value proposition",
        }

        return recommendations.get(stage, "Review and determine next steps")

    def _detect_stalled_lead(
        self, project_id: str, prospect_id: str, stage: str
    ) -> Optional[str]:
        """Detect if a lead is stalled in the current stage."""
        # Get time in current stage
        stage_record = self.get_pipeline_stage(project_id, prospect_id)
        if not stage_record:
            return None

        time_in_stage = datetime.now(timezone.utc) - stage_record.stage_entered_at
        days_in_stage = time_in_stage.days

        # Stage-specific stall thresholds
        stall_thresholds = {
            "qualification": 14,  # 2 weeks
            "contacted": 7,       # 1 week
            "engaged": 14,        # 2 weeks
            "opportunity": 30,    # 1 month
            "negotiation": 21,    # 3 weeks
        }

        threshold = stall_thresholds.get(stage, 30)

        if days_in_stage > threshold:
            # Check for recent activity
            recent_interactions = self.session.execute(
                select(func.count(CrmInteraction.id)).where(
                    CrmInteraction.project_id == project_id,
                    CrmInteraction.prospect_id == prospect_id,
                    CrmInteraction.occurred_at >= datetime.now(timezone.utc) - timedelta(days=7),
                )
            ).scalar() or 0

            if recent_interactions == 0:
                return f"No activity for {days_in_stage} days in {stage} stage"

        return None

    def _calculate_time_in_stage(self, stage: PipelineStage) -> Decimal:
        """Calculate time spent in current stage."""
        if not stage.stage_entered_at:
            return Decimal("0")

        time_delta = datetime.now(timezone.utc) - stage.stage_entered_at
        hours = time_delta.total_seconds() / 3600
        return Decimal(str(round(hours, 2)))

    def _estimate_conversion_probability(
        self, project_id: str, prospect_id: str
    ) -> Optional[Decimal]:
        """Estimate conversion probability based on available data."""
        # Get lead score
        lead_score = self.session.execute(
            select(LeadScore).where(
                LeadScore.project_id == project_id,
                LeadScore.prospect_id == prospect_id,
            ).order_by(LeadScore.scored_at.desc())
        ).scalar_one_or_none()

        if lead_score and lead_score.conversion_probability:
            return lead_score.conversion_probability

        # Fallback: use stage-based probability
        stage = self.get_pipeline_stage(project_id, prospect_id)
        if not stage:
            return None

        stage_probabilities = {
            "qualification": Decimal("0.1"),
            "contacted": Decimal("0.2"),
            "engaged": Decimal("0.4"),
            "opportunity": Decimal("0.6"),
            "negotiation": Decimal("0.8"),
            "converted": Decimal("1.0"),
            "lost": Decimal("0.0"),
            "reopened": Decimal("0.3"),
        }

        return stage_probabilities.get(stage.current_stage, Decimal("0.1"))

    def _calculate_churn_risk(
        self, project_id: str, prospect_id: str
    ) -> Optional[Decimal]:
        """Calculate churn risk for a prospect."""
        # Get recent interactions
        recent_interactions = self.session.execute(
            select(CrmInteraction).where(
                CrmInteraction.project_id == project_id,
                CrmInteraction.prospect_id == prospect_id,
                CrmInteraction.occurred_at >= datetime.now(timezone.utc) - timedelta(days=90),
            ).order_by(CrmInteraction.occurred_at.desc())
        ).scalars().all()

        if not recent_interactions:
            return Decimal("0.8")  # High risk if no recent activity

        # Calculate engagement score
        positive_interactions = sum(
            1 for i in recent_interactions
            if i.interaction_type in ("meeting", "demo", "call")
        )

        engagement_rate = positive_interactions / len(recent_interactions) if recent_interactions else 0

        # Calculate time since last interaction
        last_interaction = recent_interactions[0]
        days_since_last = (datetime.now(timezone.utc) - last_interaction.occurred_at).days

        # Churn risk factors
        risk = Decimal("0.0")

        # Low engagement increases risk
        if engagement_rate < 0.3:
            risk += Decimal("0.3")

        # Time since last interaction increases risk
        if days_since_last > 30:
            risk += Decimal("0.2")
        elif days_since_last > 60:
            risk += Decimal("0.4")

        # Negative interactions increase risk
        negative_keywords = ["no", "not interested", "unsubscribe", "complaint"]
        negative_count = sum(
            1 for i in recent_interactions
            if any(kw in (i.summary or "").lower() for kw in negative_keywords)
        )

        if negative_count > 0:
            risk += Decimal(str(min(0.5, negative_count * 0.2)))

        return min(risk, Decimal("1.0"))

    def sync_with_crm_lifecycle(
        self, project_id: str, prospect_id: str
    ) -> PipelineStage:
        """Sync pipeline stage with CRM lifecycle status."""
        prospect = self.session.execute(
            select(Prospect).where(
                Prospect.id == prospect_id,
                Prospect.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not prospect:
            raise NotFoundError("Prospect not found")

        # Map CRM lifecycle to pipeline stage
        crm_stage = prospect.lifecycle_status or "new"
        pipeline_stage = self.STAGE_MAPPING.get(crm_stage, "qualification")

        return self.update_pipeline_stage(
            project_id, prospect_id, pipeline_stage
        )

    def get_stalled_leads(
        self, project_id: str, days_threshold: int = 14
    ) -> list[PipelineStage]:
        """Get leads that have been stalled for too long."""
        stages = self.session.execute(
            select(PipelineStage).where(
                PipelineStage.project_id == project_id,
                PipelineStage.stalled_reason.isnot(None),
            )
        ).scalars().all()

        stalled = []
        for stage in stages:
            if stage.stage_entered_at:
                # Handle timezone-aware vs timezone-naive datetimes
                stage_time = stage.stage_entered_at
                if stage_time.tzinfo is None:
                    stage_time = stage_time.replace(tzinfo=timezone.utc)
                days_in_stage = (datetime.now(timezone.utc) - stage_time).days
                if days_in_stage >= days_threshold:
                    stalled.append(stage)

        return stalled

    def get_high_priority_leads(
        self, project_id: str
    ) -> list[PipelineStage]:
        """Get leads with high conversion probability or low churn risk."""
        stages = self.session.execute(
            select(PipelineStage).where(
                PipelineStage.project_id == project_id,
            )
        ).scalars().all()

        high_priority = []
        for stage in stages:
            is_high_conversion = stage.conversion_probability and stage.conversion_probability > Decimal("0.7")
            is_low_churn = stage.churn_risk and stage.churn_risk < Decimal("0.3")

            if is_high_conversion or is_low_churn:
                high_priority.append(stage)

        return high_priority

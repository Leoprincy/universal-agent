"""Message experimentation service for autonomous sales agent.

Implements controlled message testing with statistical analysis and
variant management.
"""

from __future__ import annotations

import logging
import math
import random
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import select, func, and_
from sqlalchemy.orm import Session

from app.database.models import (
    MessageExperiment,
    SalesMessage,
    Prospect,
    CrmContact,
)
from app.core.errors import NotFoundError, UnprocessableEntityError as ValidationError

logger = logging.getLogger(__name__)


class MessageExperimentService:
    """Message experimentation service with statistical analysis."""

    def __init__(self, session: Session):
        self.session = session

    def create_experiment(
        self,
        project_id: str,
        name: str,
        message_type: str,
        variants: list[dict[str, Any]],
        description: Optional[str] = None,
        audience_filter: Optional[dict[str, Any]] = None,
        created_by: str = "system",
    ) -> MessageExperiment:
        """Create a message experiment."""
        # Validate variants
        if len(variants) < 2:
            raise ValidationError("At least 2 variants required for experimentation")

        for variant in variants:
            if "id" not in variant or "content" not in variant:
                raise ValidationError("Each variant must have 'id' and 'content'")

        experiment = MessageExperiment(
            project_id=project_id,
            name=name,
            description=description,
            message_type=message_type,
            variants_json=variants,
            audience_filter=audience_filter,
            status="draft",
            created_by=created_by,
        )

        self.session.add(experiment)
        self.session.commit()
        self.session.refresh(experiment)

        return experiment

    def start_experiment(
        self, project_id: str, experiment_id: str
    ) -> MessageExperiment:
        """Start a message experiment."""
        experiment = self._get_experiment(project_id, experiment_id)

        if experiment.status != "draft":
            raise ValidationError("Experiment must be in draft status to start")

        experiment.status = "active"
        experiment.started_at = datetime.now(timezone.utc)
        experiment.updated_at = datetime.now(timezone.utc)

        self.session.commit()
        self.session.refresh(experiment)

        return experiment

    def pause_experiment(
        self, project_id: str, experiment_id: str
    ) -> MessageExperiment:
        """Pause a running experiment."""
        experiment = self._get_experiment(project_id, experiment_id)

        if experiment.status != "active":
            raise ValidationError("Experiment must be active to pause")

        experiment.status = "paused"
        experiment.updated_at = datetime.now(timezone.utc)

        self.session.commit()
        self.session.refresh(experiment)

        return experiment

    def complete_experiment(
        self, project_id: str, experiment_id: str
    ) -> MessageExperiment:
        """Complete an experiment and calculate results."""
        experiment = self._get_experiment(project_id, experiment_id)

        if experiment.status not in ("active", "paused"):
            raise ValidationError("Experiment must be active or paused to complete")

        # Calculate results
        results = self._calculate_experiment_results(project_id, experiment)
        experiment.variant_results = results
        experiment.total_sent = sum(v.get("sent", 0) for v in results.values())
        experiment.total_replies = sum(v.get("replies", 0) for v in results.values())
        experiment.total_conversions = sum(v.get("conversions", 0) for v in results.values())

        # Determine statistical significance
        significance = self._calculate_statistical_significance(results)
        experiment.statistical_significance = significance

        # Determine winning variant
        winning_variant = self._determine_winning_variant(results, significance)
        experiment.winning_variant = winning_variant

        experiment.status = "completed"
        experiment.completed_at = datetime.now(timezone.utc)
        experiment.updated_at = datetime.now(timezone.utc)

        self.session.commit()
        self.session.refresh(experiment)

        return experiment

    def assign_variant(
        self,
        project_id: str,
        experiment_id: str,
        prospect_id: str,
    ) -> dict[str, Any]:
        """Assign a variant to a prospect for an experiment."""
        experiment = self._get_experiment(project_id, experiment_id)

        if experiment.status != "active":
            raise ValidationError("Experiment is not active")

        # Check if prospect already assigned
        existing = self.session.execute(
            select(SalesMessage).where(
                SalesMessage.project_id == project_id,
                SalesMessage.experiment_id == experiment_id,
                SalesMessage.prospect_id == prospect_id,
            )
        ).scalar_one_or_none()

        if existing:
            return {
                "variant_id": existing.variant_id,
                "experiment_group": existing.experiment_group,
                "already_assigned": True,
            }

        # Assign variant randomly
        variants = experiment.variants_json
        variant = random.choice(variants)

        return {
            "variant_id": variant["id"],
            "experiment_group": variant.get("group", "control"),
            "variant_content": variant.get("content", {}),
            "already_assigned": False,
        }

    def record_message_sent(
        self,
        project_id: str,
        experiment_id: str,
        variant_id: str,
        prospect_id: str,
        message_id: str,
    ) -> None:
        """Record that a message was sent for an experiment."""
        experiment = self._get_experiment(project_id, experiment_id)

        if experiment.status != "active":
            return

        # Update variant results
        results = experiment.variant_results or {}
        if variant_id not in results:
            results[variant_id] = {
                "sent": 0,
                "replies": 0,
                "conversions": 0,
                "opens": 0,
                "clicks": 0,
            }

        results[variant_id]["sent"] += 1
        experiment.variant_results = results
        experiment.total_sent += 1
        experiment.updated_at = datetime.now(timezone.utc)

        self.session.commit()

    def record_message_reply(
        self,
        project_id: str,
        experiment_id: str,
        variant_id: str,
        prospect_id: str,
        message_id: str,
    ) -> None:
        """Record that a message received a reply."""
        experiment = self._get_experiment(project_id, experiment_id)

        if experiment.status != "active":
            return

        # Update variant results
        results = experiment.variant_results or {}
        if variant_id not in results:
            results[variant_id] = {
                "sent": 0,
                "replies": 0,
                "conversions": 0,
                "opens": 0,
                "clicks": 0,
            }

        results[variant_id]["replies"] += 1
        experiment.variant_results = results
        experiment.total_replies += 1
        experiment.updated_at = datetime.now(timezone.utc)

        self.session.commit()

    def record_message_conversion(
        self,
        project_id: str,
        experiment_id: str,
        variant_id: str,
        prospect_id: str,
        message_id: str,
    ) -> None:
        """Record that a message led to a conversion."""
        experiment = self._get_experiment(project_id, experiment_id)

        if experiment.status != "active":
            return

        # Update variant results
        results = experiment.variant_results or {}
        if variant_id not in results:
            results[variant_id] = {
                "sent": 0,
                "replies": 0,
                "conversions": 0,
                "opens": 0,
                "clicks": 0,
            }

        results[variant_id]["conversions"] += 1
        experiment.variant_results = results
        experiment.total_conversions += 1
        experiment.updated_at = datetime.now(timezone.utc)

        self.session.commit()

    def _get_experiment(
        self, project_id: str, experiment_id: str
    ) -> MessageExperiment:
        """Get an experiment by ID."""
        experiment = self.session.execute(
            select(MessageExperiment).where(
                MessageExperiment.id == experiment_id,
                MessageExperiment.project_id == project_id,
            )
        ).scalar_one_or_none()

        if not experiment:
            raise NotFoundError("Experiment not found")

        return experiment

    def _calculate_experiment_results(
        self, project_id: str, experiment: MessageExperiment
    ) -> dict[str, dict[str, int]]:
        """Calculate experiment results from message data."""
        results = {}

        # Initialize results for all variants
        for variant in experiment.variants_json:
            variant_id = variant["id"]
            results[variant_id] = {
                "sent": 0,
                "replies": 0,
                "conversions": 0,
                "opens": 0,
                "clicks": 0,
            }

        # Get all messages for this experiment
        messages = self.session.execute(
            select(SalesMessage).where(
                SalesMessage.project_id == project_id,
                SalesMessage.experiment_id == experiment.id,
            )
        ).scalars().all()

        # Aggregate results
        for message in messages:
            if message.variant_id and message.variant_id in results:
                variant_results = results[message.variant_id]

                # Count sent messages
                if message.status in ("sent", "delivered", "opened", "clicked", "replied", "converted"):
                    variant_results["sent"] += 1

                # Count replies
                if message.status in ("replied", "converted") or message.replied_at:
                    variant_results["replies"] += 1

                # Count conversions
                if message.status == "converted" or message.converted_at:
                    variant_results["conversions"] += 1

                # Count opens
                if message.opened_at:
                    variant_results["opens"] += 1

                # Count clicks
                if message.clicked_at:
                    variant_results["clicks"] += 1

        return results

    def _calculate_statistical_significance(
        self, results: dict[str, dict[str, int]]
    ) -> Optional[Decimal]:
        """Calculate statistical significance using chi-square test."""
        if len(results) < 2:
            return None

        # Get reply rates for each variant
        variant_data = []
        for variant_id, data in results.items():
            sent = data.get("sent", 0)
            replies = data.get("replies", 0)

            if sent > 0:
                reply_rate = replies / sent
                variant_data.append({
                    "variant_id": variant_id,
                    "sent": sent,
                    "replies": replies,
                    "reply_rate": reply_rate,
                })

        if len(variant_data) < 2:
            return None

        # Calculate chi-square statistic
        total_sent = sum(v["sent"] for v in variant_data)
        total_replies = sum(v["replies"] for v in variant_data)

        if total_sent == 0 or total_replies == 0:
            return None

        expected_reply_rate = total_replies / total_sent
        chi_square = 0

        for variant in variant_data:
            expected_replies = variant["sent"] * expected_reply_rate
            observed_replies = variant["replies"]

            if expected_replies > 0:
                chi_square += (observed_replies - expected_replies) ** 2 / expected_replies

        # Convert chi-square to p-value (simplified)
        # For 2 variants, df=1, p-value approximation
        if chi_square > 3.84:  # Critical value for p < 0.05
            return Decimal("0.05")
        elif chi_square > 2.71:  # Critical value for p < 0.10
            return Decimal("0.10")
        else:
            return Decimal("0.50")

    def _determine_winning_variant(
        self,
        results: dict[str, dict[str, int]],
        significance: Optional[Decimal],
    ) -> Optional[str]:
        """Determine the winning variant based on results and significance."""
        if not significance or significance > Decimal("0.10"):
            return None  # Not statistically significant

        # Find variant with highest reply rate
        best_variant = None
        best_rate = 0

        for variant_id, data in results.items():
            sent = data.get("sent", 0)
            replies = data.get("replies", 0)

            if sent > 0:
                reply_rate = replies / sent
                if reply_rate > best_rate:
                    best_rate = reply_rate
                    best_variant = variant_id

        return best_variant

    def get_experiment(
        self, project_id: str, experiment_id: str
    ) -> MessageExperiment:
        """Get an experiment by ID."""
        return self._get_experiment(project_id, experiment_id)

    def list_experiments(
        self,
        project_id: str,
        status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[MessageExperiment], int]:
        """List experiments with filters."""
        stmt = select(MessageExperiment).where(
            MessageExperiment.project_id == project_id
        )
        count_stmt = select(func.count(MessageExperiment.id)).where(
            MessageExperiment.project_id == project_id
        )

        if status:
            stmt = stmt.where(MessageExperiment.status == status)
            count_stmt = count_stmt.where(MessageExperiment.status == status)

        total = self.session.execute(count_stmt).scalar() or 0
        experiments = self.session.execute(
            stmt.order_by(MessageExperiment.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).scalars().all()

        return experiments, total

    def get_experiment_results(
        self, project_id: str, experiment_id: str
    ) -> dict[str, Any]:
        """Get detailed experiment results."""
        experiment = self._get_experiment(project_id, experiment_id)

        return {
            "experiment_id": experiment.id,
            "name": experiment.name,
            "status": experiment.status,
            "message_type": experiment.message_type,
            "variants": experiment.variants_json,
            "results": experiment.variant_results,
            "total_sent": experiment.total_sent,
            "total_replies": experiment.total_replies,
            "total_conversions": experiment.total_conversions,
            "statistical_significance": experiment.statistical_significance,
            "winning_variant": experiment.winning_variant,
            "started_at": experiment.started_at,
            "completed_at": experiment.completed_at,
        }

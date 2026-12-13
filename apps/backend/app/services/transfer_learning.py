"""Transfer learning service for tracking outcomes and improving recommendations.

Tracks predicted vs actual results and learns from transfer experiences.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select, and_, func
from sqlalchemy.orm import Session

from app.database.models import (
    TransferOutcome,
    TransferLearning,
    StrategyAdaptation,
    Experiment,
    ExperimentOutcome,
    Project,
)
from app.services.strategy_adaptation import StrategyAdaptationService

logger = logging.getLogger(__name__)


class TransferLearningService:
    """Transfer learning service for outcome tracking and improvement."""

    def __init__(self, session: Session):
        self.session = session
        self.adaptation_service = StrategyAdaptationService(session)

    def record_transfer_outcome(
        self,
        adaptation_id: str,
        project_id: str,
        actual_suitability: float,
        actual_outcome: dict,
    ) -> TransferOutcome:
        """Record the outcome of a transfer experiment."""
        adaptation = self.session.execute(
            select(StrategyAdaptation).where(
                and_(
                    StrategyAdaptation.id == adaptation_id,
                    StrategyAdaptation.dest_project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not adaptation:
            raise ValueError(f"Adaptation {adaptation_id} not found")

        # Calculate evaluation score
        evaluation_score = self._calculate_evaluation_score(
            adaptation, actual_suitability, actual_outcome
        )

        # Create outcome record
        outcome = TransferOutcome(
            adaptation_id=adaptation_id,
            project_id=project_id,
            predicted_suitability=float(adaptation.transfer_confidence),
            actual_suitability=actual_suitability,
            predicted_outcome=adaptation.expected_outcomes_json,
            actual_outcome=actual_outcome,
            success_factors_json=self._identify_success_factors(
                adaptation, actual_suitability, actual_outcome
            ),
            failure_factors_json=self._identify_failure_factors(
                adaptation, actual_suitability, actual_outcome
            ),
            context_differences_json=self._identify_context_differences(
                adaptation, actual_outcome
            ),
            evaluation_score=evaluation_score,
            confidence=self._calculate_outcome_confidence(adaptation, actual_outcome),
            status="completed",
            evaluated_at=datetime.now(timezone.utc),
        )

        self.session.add(outcome)
        self.session.commit()

        # Extract learnings from outcome
        self._extract_learnings(outcome, adaptation)

        return outcome

    def _calculate_evaluation_score(
        self,
        adaptation: StrategyAdaptation,
        actual_suitability: float,
        actual_outcome: dict,
    ) -> float:
        """Calculate evaluation score for transfer outcome."""
        predicted = float(adaptation.transfer_confidence)

        # Accuracy of prediction
        prediction_accuracy = 1.0 - abs(predicted - actual_suitability)

        # Outcome quality (if available)
        outcome_quality = 0.5  # Default
        if actual_outcome:
            if actual_outcome.get("success"):
                outcome_quality = 0.8
            elif actual_outcome.get("partial_success"):
                outcome_quality = 0.6
            else:
                outcome_quality = 0.3

        # Combined score
        score = (prediction_accuracy * 0.6) + (outcome_quality * 0.4)
        return min(1.0, score)

    def _identify_success_factors(
        self,
        adaptation: StrategyAdaptation,
        actual_suitability: float,
        actual_outcome: dict,
    ) -> list[dict]:
        """Identify factors that contributed to success."""
        factors = []

        predicted = float(adaptation.transfer_confidence)
        if actual_suitability >= predicted:
            factors.append({
                "factor": "prediction_accuracy",
                "description": "Actual performance met or exceeded prediction",
                "impact": "positive",
            })

        if adaptation.transfer_classification == "suitable_for_recommendation":
            factors.append({
                "factor": "high_confidence_classification",
                "description": "High-confidence classification was appropriate",
                "impact": "positive",
            })

        if actual_outcome and actual_outcome.get("success"):
            factors.append({
                "factor": "successful_execution",
                "description": "Transfer executed successfully",
                "impact": "positive",
            })

        return factors

    def _identify_failure_factors(
        self,
        adaptation: StrategyAdaptation,
        actual_suitability: float,
        actual_outcome: dict,
    ) -> list[dict]:
        """Identify factors that contributed to failure."""
        factors = []

        predicted = float(adaptation.transfer_confidence)
        if actual_suitability < predicted * 0.7:
            factors.append({
                "factor": "prediction_overestimate",
                "description": "Actual performance significantly below prediction",
                "impact": "negative",
            })

        if adaptation.incompatible_assumptions_json:
            factors.append({
                "factor": "incompatible_assumptions",
                "description": f"{len(adaptation.incompatible_assumptions_json)} incompatible assumptions identified",
                "impact": "negative",
            })

        if actual_outcome and actual_outcome.get("failure"):
            factors.append({
                "factor": "execution_failure",
                "description": "Transfer execution failed",
                "impact": "negative",
            })

        return factors

    def _identify_context_differences(
        self, adaptation: StrategyAdaptation, actual_outcome: dict
    ) -> list[dict]:
        """Identify context differences that affected performance."""
        differences = []

        # Check adaptation explanations for context differences
        explanations = adaptation.adaptation_explanations_json or {}
        if explanations.get("difference_factors"):
            for diff in explanations["difference_factors"]:
                differences.append({
                    "difference": diff,
                    "impact": "unknown",
                    "evidence": "Identified during adaptation",
                })

        # Check actual outcome for additional context
        if actual_outcome and actual_outcome.get("context_notes"):
            for note in actual_outcome["context_notes"]:
                differences.append({
                    "difference": note,
                    "impact": "observed",
                    "evidence": "Reported in outcome",
                })

        return differences

    def _calculate_outcome_confidence(
        self, adaptation: StrategyAdaptation, actual_outcome: dict
    ) -> float:
        """Calculate confidence in outcome evaluation."""
        confidence = 0.5

        # More data = higher confidence
        if actual_outcome and actual_outcome.get("sample_size", 0) > 10:
            confidence += 0.2

        # Clear outcome = higher confidence
        if actual_outcome and (actual_outcome.get("success") or actual_outcome.get("failure")):
            confidence += 0.2

        # High adaptation confidence = higher outcome confidence
        if float(adaptation.transfer_confidence) >= 0.7:
            confidence += 0.1

        return min(0.95, confidence)

    def _extract_learnings(
        self, outcome: TransferOutcome, adaptation: StrategyAdaptation
    ) -> None:
        """Extract learnings from transfer outcome."""
        learnings = []

        # Success pattern learning
        if outcome.evaluation_score >= 0.7:
            learnings.append({
                "type": "success_pattern",
                "pattern": f"Successful transfer with {float(outcome.predicted_suitability):.2f} predicted suitability",
                "context": f"Adaptation {adaptation.id} achieved {float(outcome.actual_suitability):.2f} actual suitability",
                "confidence": float(outcome.confidence),
                "evidence": {
                    "adaptation_id": adaptation.id,
                    "predicted": float(outcome.predicted_suitability),
                    "actual": float(outcome.actual_suitability),
                    "evaluation_score": float(outcome.evaluation_score),
                },
            })

        # Failure pattern learning
        if outcome.evaluation_score < 0.4:
            learnings.append({
                "type": "failure_pattern",
                "pattern": f"Failed transfer with {float(outcome.predicted_suitability):.2f} predicted suitability",
                "context": f"Adaptation {adaptation.id} achieved only {float(outcome.actual_suitability):.2f} actual suitability",
                "confidence": float(outcome.confidence),
                "evidence": {
                    "adaptation_id": adaptation.id,
                    "predicted": float(outcome.predicted_suitability),
                    "actual": float(outcome.actual_suitability),
                    "evaluation_score": float(outcome.evaluation_score),
                },
            })

        # Context factor learning
        if outcome.context_differences_json:
            for diff in outcome.context_differences_json:
                learnings.append({
                    "type": "context_factor",
                    "pattern": f"Context difference affected transfer: {diff.get('difference', 'unknown')}",
                    "context": f"Impact: {diff.get('impact', 'unknown')}",
                    "confidence": float(outcome.confidence) * 0.8,
                    "evidence": {
                        "adaptation_id": adaptation.id,
                        "difference": diff,
                    },
                })

        # Create learning records
        for learning in learnings:
            self._create_learning_record(outcome.project_id, learning, outcome)

    def _create_learning_record(
        self, project_id: str, learning: dict, outcome: TransferOutcome
    ) -> TransferLearning:
        """Create a transfer learning record."""
        # Get adaptation to access source_project_id
        adaptation = self.session.execute(
            select(StrategyAdaptation).where(StrategyAdaptation.id == outcome.adaptation_id)
        ).scalar_one_or_none()

        # Check for existing similar learning
        existing = self.session.execute(
            select(TransferLearning).where(
                and_(
                    TransferLearning.project_id == project_id,
                    TransferLearning.learning_type == learning["type"],
                    TransferLearning.pattern == learning["pattern"],
                )
            )
        ).scalar_one_or_none()

        if existing:
            # Update existing learning
            existing.confidence = max(existing.confidence, learning["confidence"])
            existing.evidence_json = learning["evidence"]
            existing.validated_at = datetime.now(timezone.utc)
            self.session.commit()
            return existing

        # Create new learning
        learning_record = TransferLearning(
            project_id=project_id,
            learning_type=learning["type"],
            source_adaptation_id=outcome.adaptation_id,
            dest_project_id=project_id,
            pattern=learning["pattern"],
            context=learning["context"],
            evidence_json=learning["evidence"],
            confidence=learning["confidence"],
            validation_status="validated",
            validated_at=datetime.now(timezone.utc),
            applicable_to_json={
                "source_project_id": adaptation.source_project_id if adaptation else None,
                "dest_project_id": project_id,
            },
        )

        self.session.add(learning_record)
        self.session.commit()
        return learning_record

    def get_transfer_outcomes(
        self, project_id: str, limit: int = 100
    ) -> list[TransferOutcome]:
        """Get transfer outcomes for a project."""
        return list(
            self.session.execute(
                select(TransferOutcome)
                .where(TransferOutcome.project_id == project_id)
                .order_by(TransferOutcome.created_at.desc())
                .limit(limit)
            ).scalars().all()
        )

    def get_transfer_learnings(
        self,
        project_id: str,
        learning_type: Optional[str] = None,
        validation_status: Optional[str] = None,
        limit: int = 100,
    ) -> list[TransferLearning]:
        """Get transfer learnings for a project."""
        query = select(TransferLearning).where(
            TransferLearning.project_id == project_id
        )

        if learning_type:
            query = query.where(TransferLearning.learning_type == learning_type)
        if validation_status:
            query = query.where(TransferLearning.validation_status == validation_status)

        return list(
            self.session.execute(
                query.order_by(TransferLearning.created_at.desc()).limit(limit)
            ).scalars().all()
        )

    def get_transfer_statistics(self, project_id: str) -> dict:
        """Get transfer statistics for a project."""
        outcomes = self.get_transfer_outcomes(project_id, limit=1000)
        learnings = self.get_transfer_learnings(project_id, limit=1000)

        if not outcomes:
            return {
                "total_transfers": 0,
                "avg_evaluation_score": 0.0,
                "success_rate": 0.0,
                "learning_count": len(learnings),
            }

        scores = [float(o.evaluation_score) for o in outcomes]
        successes = sum(1 for o in outcomes if o.evaluation_score >= 0.7)

        return {
            "total_transfers": len(outcomes),
            "avg_evaluation_score": sum(scores) / len(scores),
            "success_rate": successes / len(outcomes),
            "learning_count": len(learnings),
            "avg_predicted_suitability": sum(float(o.predicted_suitability) for o in outcomes) / len(outcomes),
            "avg_actual_suitability": sum(float(o.actual_suitability) for o in outcomes) / len(outcomes),
        }

    def improve_transfer_recommendations(
        self, project_id: str, source_project_id: str, dest_project_id: str
    ) -> dict:
        """Improve transfer recommendations based on learnings."""
        # Get relevant learnings
        learnings = self.get_transfer_learnings(
            project_id,
            validation_status="validated",
            limit=100,
        )

        # Filter learnings applicable to this transfer
        applicable_learnings = []
        for learning in learnings:
            if learning.applicable_to_json:
                if (
                    learning.applicable_to_json.get("source_project_id") == source_project_id
                    or learning.applicable_to_json.get("dest_project_id") == dest_project_id
                ):
                    applicable_learnings.append(learning)

        # Calculate adjustment factors
        adjustments = {
            "confidence_adjustment": 0.0,
            "risk_factors": [],
            "success_factors": [],
        }

        for learning in applicable_learnings:
            if learning.learning_type == "success_pattern":
                adjustments["confidence_adjustment"] += float(learning.confidence) * 0.1
                adjustments["success_factors"].append(learning.pattern)
            elif learning.learning_type == "failure_pattern":
                adjustments["confidence_adjustment"] -= float(learning.confidence) * 0.1
                adjustments["risk_factors"].append(learning.pattern)
            elif learning.learning_type == "context_factor":
                adjustments["risk_factors"].append(learning.pattern)

        return {
            "adjustments": adjustments,
            "applicable_learnings": len(applicable_learnings),
            "recommendation": "improved" if applicable_learnings else "no_change",
        }

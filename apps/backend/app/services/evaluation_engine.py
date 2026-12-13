"""Unified evaluation service for UGA tasks and actions.

Measures objective and qualitative metrics, supports LLM-as-a-Judge,
and persists evaluation records with evidence.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import (
    Job,
    Experiment,
    ExperimentOutcome,
    ExperimentEvaluation,
    TaskEvaluation,
    LearningRecord,
)

logger = logging.getLogger(__name__)


class EvaluationEngine:
    """Unified evaluation engine for tasks, actions, and experiments."""

    def __init__(self, session: Session):
        self.session = session

    def evaluate_job(self, job: Job, project_id: str) -> TaskEvaluation:
        """Evaluate a completed job with objective and qualitative metrics."""
        # Objective metrics
        objective_metrics = {
            "completed": job.status == "completed",
            "failed": job.status == "failed",
            "cancelled": job.status == "cancelled",
            "duration_ms": self._calculate_duration_ms(job),
            "attempt_count": job.attempt_count,
            "max_attempts": job.max_attempts,
            "retry_count": max(0, job.attempt_count - 1),
            "error_count": 1 if job.last_error else 0,
            "timeout_occurred": "timeout" in (job.last_error or "").lower(),
        }

        # Qualitative metrics (if available)
        qualitative_metrics = None
        if job.result_json:
            qualitative_metrics = self._extract_qualitative_metrics(job.result_json)

        # Calculate overall score
        overall_score = self._calculate_overall_score(
            objective_metrics, qualitative_metrics
        )

        # Determine confidence
        confidence = self._calculate_confidence(objective_metrics, qualitative_metrics)

        # Create evaluation record
        evaluation = TaskEvaluation(
            project_id=project_id,
            evaluation_type="job",
            target_id=job.id,
            target_type="job",
            objective_metrics_json=objective_metrics,
            qualitative_metrics_json=qualitative_metrics,
            overall_score=overall_score,
            confidence=confidence,
            evaluator_type="deterministic",
            evaluation_version="1.0",
            evidence_json={
                "job_id": job.id,
                "job_type": job.job_type,
                "status": job.status,
                "created_at": job.created_at.isoformat() if job.created_at else None,
                "completed_at": job.completed_at.isoformat() if job.completed_at else None,
            },
            evaluated_at=datetime.now(timezone.utc),
        )

        self.session.add(evaluation)
        self.session.commit()
        return evaluation

    def evaluate_experiment(self, experiment: Experiment, project_id: str) -> TaskEvaluation:
        """Evaluate an experiment with outcomes and evaluations."""
        # Get experiment outcomes
        outcomes = self.session.execute(
            select(ExperimentOutcome).where(
                ExperimentOutcome.experiment_id == experiment.id
            )
        ).scalars().all()

        # Get experiment evaluations
        evals = self.session.execute(
            select(ExperimentEvaluation).where(
                ExperimentEvaluation.experiment_id == experiment.id
            )
        ).scalars().all()

        # Objective metrics
        objective_metrics = {
            "status": experiment.status,
            "outcome_count": len(outcomes),
            "evaluation_count": len(evals),
            "has_success_criteria": experiment.success_criteria_json is not None,
            "started": experiment.started_at is not None,
            "completed": experiment.status == "completed",
        }

        # Calculate outcome metrics
        if outcomes:
            values = [float(o.value) for o in outcomes]
            objective_metrics.update({
                "avg_outcome_value": sum(values) / len(values),
                "min_outcome_value": min(values),
                "max_outcome_value": max(values),
                "outcome_variance": self._calculate_variance(values),
            })

        # Qualitative metrics from evaluations
        qualitative_metrics = None
        if evals:
            verdicts = [e.verdict for e in evals]
            qualitative_metrics = {
                "verdicts": verdicts,
                "success_count": verdicts.count("succeeded"),
                "failure_count": verdicts.count("failed"),
                "inconclusive_count": verdicts.count("inconclusive"),
            }

        # Calculate scores
        overall_score = self._calculate_experiment_score(
            objective_metrics, qualitative_metrics
        )
        confidence = self._calculate_experiment_confidence(
            objective_metrics, qualitative_metrics
        )

        evaluation = TaskEvaluation(
            project_id=project_id,
            evaluation_type="experiment",
            target_id=experiment.id,
            target_type="experiment",
            objective_metrics_json=objective_metrics,
            qualitative_metrics_json=qualitative_metrics,
            overall_score=overall_score,
            confidence=confidence,
            evaluator_type="deterministic",
            evaluation_version="1.0",
            evidence_json={
                "experiment_id": experiment.id,
                "experiment_name": experiment.name,
                "status": experiment.status,
                "outcomes": [o.id for o in outcomes],
                "evaluations": [e.id for e in evals],
            },
            evaluated_at=datetime.now(timezone.utc),
        )

        self.session.add(evaluation)
        self.session.commit()
        return evaluation

    def evaluate_reflection(self, reflection_id: str, project_id: str) -> TaskEvaluation:
        """Evaluate a reflection for quality and completeness."""
        from app.database.models import Reflection

        reflection = self.session.execute(
            select(Reflection).where(
                Reflection.id == reflection_id,
                Reflection.project_id == project_id
            )
        ).scalar_one_or_none()

        if not reflection:
            raise ValueError(f"Reflection {reflection_id} not found")

        # Objective metrics
        objective_metrics = {
            "has_expected_outcome": bool(reflection.expected_outcome),
            "has_actual_outcome": bool(reflection.actual_outcome),
            "has_success_factors": reflection.success_factors_json is not None,
            "has_failure_causes": reflection.failure_causes_json is not None,
            "has_improvement_opportunities": reflection.improvement_opportunities_json is not None,
            "has_reusable_lessons": reflection.reusable_lessons_json is not None,
            "is_proven_cause": reflection.is_proven_cause,
            "confidence": float(reflection.confidence),
        }

        # Calculate completeness score
        completeness_score = sum([
            objective_metrics["has_expected_outcome"],
            objective_metrics["has_actual_outcome"],
            objective_metrics["has_success_factors"],
            objective_metrics["has_failure_causes"],
            objective_metrics["has_improvement_opportunities"],
            objective_metrics["has_reusable_lessons"],
        ]) / 6.0

        # Qualitative metrics
        qualitative_metrics = {
            "completeness_score": completeness_score,
            "confidence_level": "high" if reflection.confidence >= 0.8 else "medium" if reflection.confidence >= 0.5 else "low",
        }

        # Overall score
        overall_score = completeness_score * 0.7 + float(reflection.confidence) * 0.3

        evaluation = TaskEvaluation(
            project_id=project_id,
            evaluation_type="reflection",
            target_id=reflection.id,
            target_type="reflection",
            objective_metrics_json=objective_metrics,
            qualitative_metrics_json=qualitative_metrics,
            overall_score=overall_score,
            confidence=reflection.confidence,
            evaluator_type="deterministic",
            evaluation_version="1.0",
            evidence_json={
                "reflection_id": reflection.id,
                "trigger_type": reflection.trigger_type,
                "trigger_id": reflection.trigger_id,
            },
            evaluated_at=datetime.now(timezone.utc),
        )

        self.session.add(evaluation)
        self.session.commit()
        return evaluation

    def _calculate_duration_ms(self, job: Job) -> int:
        """Calculate job duration in milliseconds."""
        if job.started_at and job.completed_at:
            delta = job.completed_at - job.started_at
            return int(delta.total_seconds() * 1000)
        return 0

    def _extract_qualitative_metrics(self, result_json: dict) -> dict:
        """Extract qualitative metrics from job result."""
        metrics = {}
        if isinstance(result_json, dict):
            # Look for common quality indicators
            if "quality_score" in result_json:
                metrics["quality_score"] = result_json["quality_score"]
            if "completeness" in result_json:
                metrics["completeness"] = result_json["completeness"]
            if "accuracy" in result_json:
                metrics["accuracy"] = result_json["accuracy"]
        return metrics if metrics else None

    def _calculate_overall_score(
        self, objective: dict, qualitative: Optional[dict]
    ) -> float:
        """Calculate overall score from metrics."""
        # Base score from objective metrics
        base_score = 0.0

        # Success/failure weighting
        if objective.get("completed"):
            base_score += 0.5
        elif objective.get("failed"):
            base_score += 0.1
        elif objective.get("cancelled"):
            base_score += 0.2

        # Retry penalty
        retry_count = objective.get("retry_count", 0)
        base_score -= min(retry_count * 0.05, 0.2)

        # Error penalty
        if objective.get("error_count", 0) > 0:
            base_score -= 0.1

        # Duration efficiency (faster is better, up to a point)
        duration_ms = objective.get("duration_ms", 0)
        if duration_ms > 0:
            # Normalize to 0-1 score (assuming 30s is ideal)
            duration_score = min(duration_ms / 30000, 1.0)
            base_score += duration_score * 0.2

        # Qualitative adjustments
        if qualitative:
            if "quality_score" in qualitative:
                base_score += qualitative["quality_score"] * 0.2
            if "completeness" in qualitative:
                base_score += qualitative["completeness"] * 0.1

        return max(0.0, min(1.0, base_score))

    def _calculate_confidence(
        self, objective: dict, qualitative: Optional[dict]
    ) -> float:
        """Calculate confidence in the evaluation."""
        confidence = 0.5  # Base confidence

        # More data = higher confidence
        if objective.get("attempt_count", 0) > 1:
            confidence += 0.1

        # Qualitative metrics increase confidence
        if qualitative:
            confidence += 0.2

        # Clear outcomes increase confidence
        if objective.get("completed") or objective.get("failed"):
            confidence += 0.1

        return min(0.95, confidence)

    def _calculate_variance(self, values: list[float]) -> float:
        """Calculate variance of values."""
        if len(values) < 2:
            return 0.0
        mean = sum(values) / len(values)
        variance = sum((x - mean) ** 2 for x in values) / len(values)
        return variance

    def _calculate_experiment_score(
        self, objective: dict, qualitative: Optional[dict]
    ) -> float:
        """Calculate experiment score."""
        score = 0.0

        # Status weighting
        status = objective.get("status", "")
        if status == "completed":
            score += 0.4
        elif status == "running":
            score += 0.2
        elif status == "draft":
            score += 0.1

        # Outcome presence
        if objective.get("outcome_count", 0) > 0:
            score += 0.3

        # Evaluation presence
        if objective.get("evaluation_count", 0) > 0:
            score += 0.2

        # Qualitative adjustments
        if qualitative:
            success_rate = qualitative.get("success_count", 0) / max(
                qualitative.get("success_count", 0) + qualitative.get("failure_count", 0), 1
            )
            score += success_rate * 0.1

        return min(1.0, score)

    def _calculate_experiment_confidence(
        self, objective: dict, qualitative: Optional[dict]
    ) -> float:
        """Calculate experiment evaluation confidence."""
        confidence = 0.4

        if objective.get("outcome_count", 0) > 0:
            confidence += 0.2
        if objective.get("evaluation_count", 0) > 0:
            confidence += 0.2
        if objective.get("has_success_criteria"):
            confidence += 0.1

        return min(0.9, confidence)

    def get_evaluations(
        self, project_id: str, evaluation_type: Optional[str] = None, limit: int = 100
    ) -> list[TaskEvaluation]:
        """Get evaluations for a project."""
        query = select(TaskEvaluation).where(
            TaskEvaluation.project_id == project_id
        )

        if evaluation_type:
            query = query.where(TaskEvaluation.evaluation_type == evaluation_type)

        query = query.order_by(TaskEvaluation.evaluated_at.desc()).limit(limit)
        return list(self.session.execute(query).scalars().all())

    def get_evaluation_stats(self, project_id: str) -> dict:
        """Get evaluation statistics for a project."""
        evaluations = self.get_evaluations(project_id, limit=1000)

        if not evaluations:
            return {"total": 0, "avg_score": 0.0, "by_type": {}}

        scores = [float(e.overall_score) for e in evaluations]
        by_type = {}
        for e in evaluations:
            if e.evaluation_type not in by_type:
                by_type[e.evaluation_type] = []
            by_type[e.evaluation_type].append(float(e.overall_score))

        return {
            "total": len(evaluations),
            "avg_score": sum(scores) / len(scores),
            "min_score": min(scores),
            "max_score": max(scores),
            "by_type": {
                k: {
                    "count": len(v),
                    "avg_score": sum(v) / len(v),
                }
                for k, v in by_type.items()
            },
        }

"""Automated reflection service for post-task analysis.

Analyzes expected vs actual results, identifies lessons, and connects
to knowledge systems for continuous improvement.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select, and_
from sqlalchemy.orm import Session

from app.database.models import (
    Job,
    Reflection,
    LearningRecord,
    TaskEvaluation,
)

logger = logging.getLogger(__name__)


class ReflectionEngine:
    """Automated reflection engine for post-task analysis."""

    def __init__(self, session: Session):
        self.session = session

    def create_reflection(
        self,
        project_id: str,
        trigger_type: str,
        trigger_id: str,
        expected_outcome: str,
        actual_outcome: str,
        evaluation: Optional[TaskEvaluation] = None,
    ) -> Reflection:
        """Create a reflection record for a completed task."""
        # Check for duplicate reflections
        existing = self.session.execute(
            select(Reflection).where(
                and_(
                    Reflection.project_id == project_id,
                    Reflection.trigger_type == trigger_type,
                    Reflection.trigger_id == trigger_id,
                )
            )
        ).scalar_one_or_none()

        if existing:
            logger.info(f"Reflection already exists for {trigger_type}:{trigger_id}")
            return existing

        # Analyze the reflection
        analysis = self._analyze_reflection(
            expected_outcome, actual_outcome, evaluation
        )

        reflection = Reflection(
            project_id=project_id,
            trigger_type=trigger_type,
            trigger_id=trigger_id,
            expected_outcome=expected_outcome,
            actual_outcome=actual_outcome,
            success_factors_json=analysis.get("success_factors"),
            failure_causes_json=analysis.get("failure_causes"),
            incorrect_assumptions_json=analysis.get("incorrect_assumptions"),
            improvement_opportunities_json=analysis.get("improvement_opportunities"),
            reusable_lessons_json=analysis.get("reusable_lessons"),
            uncertainties_json=analysis.get("uncertainties"),
            confidence=analysis.get("confidence", 0.5),
            is_proven_cause=analysis.get("is_proven_cause", False),
            status="pending",
        )

        self.session.add(reflection)
        self.session.commit()
        return reflection

    def process_reflection(self, reflection_id: str, project_id: str) -> Reflection:
        """Process a reflection and extract lessons."""
        reflection = self.session.execute(
            select(Reflection).where(
                and_(
                    Reflection.id == reflection_id,
                    Reflection.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not reflection:
            raise ValueError(f"Reflection {reflection_id} not found")

        if reflection.status != "pending":
            logger.info(f"Reflection {reflection_id} already processed")
            return reflection

        reflection.status = "processing"
        self.session.commit()

        try:
            # Extract lessons from reflection
            lessons = self._extract_lessons(reflection)

            # Create learning records for validated lessons
            learning_record_ids = []
            for lesson in lessons:
                if lesson.get("confidence", 0) >= 0.7:  # Only high-confidence lessons
                    learning_record = self._create_learning_record(
                        project_id, lesson, reflection
                    )
                    learning_record_ids.append(learning_record.id)

            # Update reflection with results
            reflection.status = "completed"
            reflection.processed_at = datetime.now(timezone.utc)
            if learning_record_ids:
                reflection.learning_record_id = learning_record_ids[0]

            self.session.commit()
            return reflection

        except Exception as e:
            logger.error(f"Failed to process reflection {reflection_id}: {e}")
            reflection.status = "failed"
            self.session.commit()
            raise

    def _analyze_reflection(
        self,
        expected_outcome: str,
        actual_outcome: str,
        evaluation: Optional[TaskEvaluation],
    ) -> dict[str, Any]:
        """Analyze reflection to identify factors and lessons."""
        analysis = {
            "success_factors": [],
            "failure_causes": [],
            "incorrect_assumptions": [],
            "improvement_opportunities": [],
            "reusable_lessons": [],
            "uncertainties": [],
            "confidence": 0.5,
            "is_proven_cause": False,
        }

        # Compare expected vs actual
        expected_lower = expected_outcome.lower()
        actual_lower = actual_outcome.lower()

        # Success indicators
        if "success" in actual_lower or "completed" in actual_lower:
            analysis["success_factors"].append({
                "factor": "successful_completion",
                "evidence": "Task completed successfully",
                "confidence": 0.8,
            })

        # Failure indicators
        if "fail" in actual_lower or "error" in actual_lower:
            analysis["failure_causes"].append({
                "cause": "execution_failure",
                "evidence": "Task failed or encountered errors",
                "confidence": 0.7,
            })

        # Check for mismatches
        if expected_lower != actual_lower:
            analysis["incorrect_assumptions"].append({
                "assumption": "expected_outcome_matches_actual",
                "evidence": f"Expected: {expected_outcome[:100]}... Actual: {actual_outcome[:100]}...",
                "confidence": 0.6,
            })

        # Use evaluation data if available
        if evaluation:
            objective_metrics = evaluation.objective_metrics_json or {}
            if objective_metrics.get("retry_count", 0) > 0:
                analysis["failure_causes"].append({
                    "cause": "required_retries",
                    "evidence": f"Task required {objective_metrics['retry_count']} retries",
                    "confidence": 0.8,
                })

            if objective_metrics.get("timeout_occurred"):
                analysis["failure_causes"].append({
                    "cause": "timeout",
                    "evidence": "Task timed out",
                    "confidence": 0.9,
                })

            # Success factors from metrics
            if objective_metrics.get("completed"):
                analysis["success_factors"].append({
                    "factor": "no_retries_needed",
                    "evidence": "Task completed without retries",
                    "confidence": 0.7,
                })

        # Generate improvement opportunities
        if analysis["failure_causes"]:
            analysis["improvement_opportunities"].append({
                "opportunity": "address_failure_causes",
                "description": "Investigate and address identified failure causes",
                "priority": "high" if len(analysis["failure_causes"]) > 1 else "medium",
            })

        if analysis["incorrect_assumptions"]:
            analysis["improvement_opportunities"].append({
                "opportunity": "improve_expectations",
                "description": "Refine expectations based on actual outcomes",
                "priority": "medium",
            })

        # Generate reusable lessons
        for cause in analysis["failure_causes"]:
            lesson = {
                "lesson": f"Avoid {cause['cause']}",
                "context": cause["evidence"],
                "applicability": "general",
                "confidence": cause["confidence"],
            }
            analysis["reusable_lessons"].append(lesson)

        # Uncertainties
        if not analysis["failure_causes"] and not analysis["success_factors"]:
            analysis["uncertainties"].append({
                "uncertainty": "insufficient_evidence",
                "description": "Not enough information to determine causes",
            })

        # Calculate overall confidence
        all_confidences = []
        for category in ["success_factors", "failure_causes", "incorrect_assumptions"]:
            for item in analysis[category]:
                all_confidences.append(item.get("confidence", 0.5))

        if all_confidences:
            analysis["confidence"] = sum(all_confidences) / len(all_confidences)

        # Determine if causes are proven
        analysis["is_proven_cause"] = any(
            cause.get("confidence", 0) >= 0.8 for cause in analysis["failure_causes"]
        )

        return analysis

    def _extract_lessons(self, reflection: Reflection) -> list[dict]:
        """Extract lessons from reflection."""
        lessons = []

        # Extract from reusable lessons
        if reflection.reusable_lessons_json:
            for lesson in reflection.reusable_lessons_json:
                lessons.append({
                    "type": "reusable_lesson",
                    "content": lesson.get("lesson", ""),
                    "context": lesson.get("context", ""),
                    "confidence": lesson.get("confidence", 0.5),
                    "source": "reflection",
                })

        # Extract from failure causes
        if reflection.failure_causes_json:
            for cause in reflection.failure_causes_json:
                lessons.append({
                    "type": "failure_avoidance",
                    "content": f"Avoid: {cause.get('cause', 'unknown')}",
                    "context": cause.get("evidence", ""),
                    "confidence": cause.get("confidence", 0.5),
                    "source": "reflection",
                })

        # Extract from improvement opportunities
        if reflection.improvement_opportunities_json:
            for opp in reflection.improvement_opportunities_json:
                lessons.append({
                    "type": "improvement_opportunity",
                    "content": opp.get("description", ""),
                    "context": opp.get("opportunity", ""),
                    "confidence": 0.6,
                    "source": "reflection",
                })

        return lessons

    def _create_learning_record(
        self, project_id: str, lesson: dict, reflection: Reflection
    ) -> LearningRecord:
        """Create a learning record from a lesson."""
        # Create unique title
        lesson_hash = hashlib.sha256(
            lesson["content"].encode()
        ).hexdigest()[:12]
        title = f"lesson:{lesson_hash}"

        # Check for existing record
        existing = self.session.execute(
            select(LearningRecord).where(
                and_(
                    LearningRecord.project_id == project_id,
                    LearningRecord.title == title,
                )
            )
        ).scalar_one_or_none()

        if existing:
            return existing

        # Create new learning record
        learning_record = LearningRecord(
            project_id=project_id,
            title=title,
            insight=lesson["content"],
            category=lesson.get("type", "general"),
            status="candidate",
            evidence_json={
                "source": "reflection",
                "reflection_id": reflection.id,
                "context": lesson.get("context", ""),
                "confidence": lesson.get("confidence", 0.5),
                "lesson_type": lesson.get("type", "general"),
            },
        )

        self.session.add(learning_record)
        self.session.commit()
        return learning_record

    def get_reflections(
        self,
        project_id: str,
        trigger_type: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
    ) -> list[Reflection]:
        """Get reflections for a project."""
        query = select(Reflection).where(Reflection.project_id == project_id)

        if trigger_type:
            query = query.where(Reflection.trigger_type == trigger_type)
        if status:
            query = query.where(Reflection.status == status)

        query = query.order_by(Reflection.created_at.desc()).limit(limit)
        return list(self.session.execute(query).scalars().all())

    def get_pending_reflections(self, project_id: str, limit: int = 10) -> list[Reflection]:
        """Get pending reflections for processing."""
        return self.get_reflections(project_id, status="pending", limit=limit)

    def create_reflection_for_job(
        self, job: Job, evaluation: TaskEvaluation
    ) -> Reflection:
        """Create reflection for a completed job."""
        # Determine expected outcome based on job type
        expected_outcome = self._get_expected_outcome(job)

        # Determine actual outcome
        actual_outcome = self._get_actual_outcome(job, evaluation)

        return self.create_reflection(
            project_id=job.project_id,
            trigger_type="job_completion",
            trigger_id=job.id,
            expected_outcome=expected_outcome,
            actual_outcome=actual_outcome,
            evaluation=evaluation,
        )

    def _get_expected_outcome(self, job: Job) -> str:
        """Get expected outcome for a job."""
        job_type = job.job_type.lower()
        if "prospect" in job_type:
            return "Successfully discover and score prospects"
        elif "campaign" in job_type:
            return "Successfully execute email campaign"
        elif "research" in job_type:
            return "Successfully conduct market research"
        elif "analysis" in job_type:
            return "Successfully analyze data and generate insights"
        else:
            return "Successfully complete job execution"

    def _get_actual_outcome(self, job: Job, evaluation: TaskEvaluation) -> str:
        """Get actual outcome for a job."""
        if job.status == "completed":
            return "Job completed successfully"
        elif job.status == "failed":
            return f"Job failed: {job.last_error or 'Unknown error'}"
        elif job.status == "cancelled":
            return "Job was cancelled"
        else:
            return f"Job status: {job.status}"

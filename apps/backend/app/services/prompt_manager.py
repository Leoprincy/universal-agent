"""Version-controlled prompt management service.

Supports prompt templates, immutable versions, evaluation, A/B testing,
and controlled promotion with rollback.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select, and_, func
from sqlalchemy.orm import Session

from app.database.models import (
    PromptTemplate,
    PromptVersion,
    TaskEvaluation,
    ImprovementCycle,
)

logger = logging.getLogger(__name__)


class PromptManager:
    """Version-controlled prompt management."""

    def __init__(self, session: Session):
        self.session = session

    def create_template(
        self,
        project_id: str,
        name: str,
        template_type: str,
        description: Optional[str] = None,
    ) -> PromptTemplate:
        """Create a new prompt template."""
        # Check for existing template
        existing = self.session.execute(
            select(PromptTemplate).where(
                and_(
                    PromptTemplate.project_id == project_id,
                    PromptTemplate.name == name,
                )
            )
        ).scalar_one_or_none()

        if existing:
            raise ValueError(f"Template '{name}' already exists")

        template = PromptTemplate(
            project_id=project_id,
            name=name,
            description=description,
            template_type=template_type,
            status="active",
        )

        self.session.add(template)
        self.session.commit()
        return template

    def create_version(
        self,
        template_id: str,
        project_id: str,
        prompt_text: str,
        created_by: str,
        variables_json: Optional[dict] = None,
        change_description: Optional[str] = None,
        is_baseline: bool = False,
        is_candidate: bool = False,
    ) -> PromptVersion:
        """Create a new immutable prompt version."""
        template = self.session.execute(
            select(PromptTemplate).where(
                and_(
                    PromptTemplate.id == template_id,
                    PromptTemplate.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not template:
            raise ValueError(f"Template {template_id} not found")

        # Get next version number
        max_version = self.session.execute(
            select(func.max(PromptVersion.version_number)).where(
                PromptVersion.template_id == template_id
            )
        ).scalar() or 0

        version = PromptVersion(
            template_id=template_id,
            project_id=project_id,
            version_number=max_version + 1,
            prompt_text=prompt_text,
            variables_json=variables_json,
            change_description=change_description,
            created_by=created_by,
            is_baseline=is_baseline,
            is_candidate=is_candidate,
            status="draft",
        )

        self.session.add(version)
        self.session.commit()
        return version

    def activate_version(
        self, version_id: str, project_id: str, activated_by: str
    ) -> PromptVersion:
        """Activate a prompt version."""
        version = self.session.execute(
            select(PromptVersion).where(
                and_(
                    PromptVersion.id == version_id,
                    PromptVersion.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not version:
            raise ValueError(f"Version {version_id} not found")

        if version.status == "active":
            return version

        # Deactivate current active version
        template = self.session.execute(
            select(PromptTemplate).where(PromptTemplate.id == version.template_id)
        ).scalar_one_or_none()

        if template and template.active_version_id:
            current_active = self.session.execute(
                select(PromptVersion).where(PromptVersion.id == template.active_version_id)
            ).scalar_one_or_none()
            if current_active:
                current_active.status = "deprecated"
                current_active.deprecated_at = datetime.now(timezone.utc)

        # Activate new version
        version.status = "active"
        version.activated_at = datetime.now(timezone.utc)

        if template:
            template.active_version_id = version.id

        self.session.commit()
        return version

    def deprecate_version(self, version_id: str, project_id: str) -> PromptVersion:
        """Deprecate a prompt version."""
        version = self.session.execute(
            select(PromptVersion).where(
                and_(
                    PromptVersion.id == version_id,
                    PromptVersion.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not version:
            raise ValueError(f"Version {version_id} not found")

        version.status = "deprecated"
        version.deprecated_at = datetime.now(timezone.utc)

        # Clear active version if this was active
        template = self.session.execute(
            select(PromptTemplate).where(PromptTemplate.id == version.template_id)
        ).scalar_one_or_none()

        if template and template.active_version_id == version.id:
            template.active_version_id = None

        self.session.commit()
        return version

    def rollback_version(
        self, version_id: str, project_id: str, rolled_back_by: str
    ) -> PromptVersion:
        """Rollback to a previous version."""
        version = self.session.execute(
            select(PromptVersion).where(
                and_(
                    PromptVersion.id == version_id,
                    PromptVersion.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not version:
            raise ValueError(f"Version {version_id} not found")

        # Mark as rolled back
        version.status = "rolled_back"
        version.deprecated_at = datetime.now(timezone.utc)

        # Find previous version
        previous_version = self.session.execute(
            select(PromptVersion)
            .where(
                and_(
                    PromptVersion.template_id == version.template_id,
                    PromptVersion.version_number < version.version_number,
                    PromptVersion.status == "deprecated",
                )
            )
            .order_by(PromptVersion.version_number.desc())
            .limit(1)
        ).scalar_one_or_none()

        if previous_version:
            # Activate previous version
            previous_version.status = "active"
            previous_version.activated_at = datetime.now(timezone.utc)

            template = self.session.execute(
                select(PromptTemplate).where(PromptTemplate.id == version.template_id)
            ).scalar_one_or_none()
            if template:
                template.active_version_id = previous_version.id

        self.session.commit()
        return version

    def evaluate_version(
        self, version_id: str, project_id: str, evaluation_data: dict
    ) -> PromptVersion:
        """Record evaluation results for a prompt version."""
        version = self.session.execute(
            select(PromptVersion).where(
                and_(
                    PromptVersion.id == version_id,
                    PromptVersion.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not version:
            raise ValueError(f"Version {version_id} not found")

        # Update evaluation metrics
        score = evaluation_data.get("score", 0.0)
        version.evaluation_score = score
        version.evaluation_count += 1

        self.session.commit()
        return version

    def create_improvement_cycle(
        self,
        project_id: str,
        improvement_type: str,
        target_id: str,
        target_type: str,
        baseline_version_id: str,
        candidate_version_id: str,
    ) -> ImprovementCycle:
        """Create an improvement cycle for controlled promotion."""
        cycle = ImprovementCycle(
            project_id=project_id,
            improvement_type=improvement_type,
            target_id=target_id,
            target_type=target_type,
            baseline_version_id=baseline_version_id,
            candidate_version_id=candidate_version_id,
            status="evaluating",
        )

        self.session.add(cycle)
        self.session.commit()
        return cycle

    def compare_versions(
        self, baseline_version_id: str, candidate_version_id: str, project_id: str
    ) -> dict:
        """Compare baseline and candidate versions."""
        baseline = self.session.execute(
            select(PromptVersion).where(
                and_(
                    PromptVersion.id == baseline_version_id,
                    PromptVersion.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        candidate = self.session.execute(
            select(PromptVersion).where(
                and_(
                    PromptVersion.id == candidate_version_id,
                    PromptVersion.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not baseline or not candidate:
            raise ValueError("One or both versions not found")

        comparison = {
            "baseline": {
                "id": baseline.id,
                "version_number": baseline.version_number,
                "evaluation_score": float(baseline.evaluation_score) if baseline.evaluation_score else None,
                "evaluation_count": baseline.evaluation_count,
            },
            "candidate": {
                "id": candidate.id,
                "version_number": candidate.version_number,
                "evaluation_score": float(candidate.evaluation_score) if candidate.evaluation_score else None,
                "evaluation_count": candidate.evaluation_count,
            },
            "improvement_delta": None,
            "recommendation": "insufficient_data",
        }

        # Calculate improvement if both have scores
        if baseline.evaluation_score and candidate.evaluation_score:
            delta = float(candidate.evaluation_score) - float(baseline.evaluation_score)
            comparison["improvement_delta"] = delta

            if delta > 0.05:  # 5% improvement threshold
                comparison["recommendation"] = "promote"
            elif delta < -0.05:
                comparison["recommendation"] = "reject"
            else:
                comparison["recommendation"] = "insufficient_improvement"

        return comparison

    def get_template(self, template_id: str, project_id: str) -> Optional[PromptTemplate]:
        """Get a prompt template."""
        return self.session.execute(
            select(PromptTemplate).where(
                and_(
                    PromptTemplate.id == template_id,
                    PromptTemplate.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

    def get_template_versions(self, template_id: str, project_id: str) -> list[PromptVersion]:
        """Get all versions of a template."""
        return list(
            self.session.execute(
                select(PromptVersion)
                .where(
                    and_(
                        PromptVersion.template_id == template_id,
                        PromptVersion.project_id == project_id,
                    )
                )
                .order_by(PromptVersion.version_number.desc())
            ).scalars().all()
        )

    def get_active_version(self, template_id: str, project_id: str) -> Optional[PromptVersion]:
        """Get the active version of a template."""
        template = self.get_template(template_id, project_id)
        if not template or not template.active_version_id:
            return None

        return self.session.execute(
            select(PromptVersion).where(PromptVersion.id == template.active_version_id)
        ).scalar_one_or_none()

    def get_templates(self, project_id: str) -> list[PromptTemplate]:
        """Get all templates for a project."""
        return list(
            self.session.execute(
                select(PromptTemplate)
                .where(PromptTemplate.project_id == project_id)
                .order_by(PromptTemplate.name)
            ).scalars().all()
        )

    def render_prompt(
        self, version_id: str, project_id: str, variables: dict
    ) -> str:
        """Render a prompt with variables."""
        version = self.session.execute(
            select(PromptVersion).where(
                and_(
                    PromptVersion.id == version_id,
                    PromptVersion.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not version:
            raise ValueError(f"Version {version_id} not found")

        # Simple variable substitution
        prompt = version.prompt_text
        for key, value in variables.items():
            prompt = prompt.replace(f"{{{{{key}}}}}", str(value))
            prompt = prompt.replace(f"{{{key}}}", str(value))

        return prompt

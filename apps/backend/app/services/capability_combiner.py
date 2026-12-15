"""Capability Combination Engine - analyzes combinations of capabilities.

Discovers unexpected possibilities by combining individual capabilities
and analyzing their interactions, dependencies, and emergent properties.
"""

from __future__ import annotations

import itertools
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select, and_
from sqlalchemy.orm import Session

from app.database.models import Capability, CapabilityCombination, ExtractedRule
from app.intelligence.providers import get_provider, ModelProviderError
from app.core.config import Settings

logger = logging.getLogger(__name__)


class CapabilityCombiner:
    """Analyzes combinations of capabilities."""

    def __init__(self, session: Session, settings: Settings):
        self._session = session
        self._settings = settings

    async def analyze_combinations(
        self,
        project_id: str,
        max_combinations: int = 10,
    ) -> list[CapabilityCombination]:
        """Analyze all possible capability combinations.

        Args:
            project_id: Project to analyze
            max_combinations: Maximum number of combinations to analyze

        Returns:
            List of CapabilityCombination records
        """
        # Get all active capabilities
        capabilities = self._session.scalars(
            select(Capability).where(
                and_(
                    Capability.project_id == project_id,
                    Capability.is_active == True,
                )
            )
        ).all()

        if len(capabilities) < 2:
            return []

        # Generate combinations (pairs, triples, etc.)
        combinations = []
        for r in range(2, min(len(capabilities) + 1, 4)):  # Up to 3-way combinations
            for combo in itertools.combinations(capabilities, r):
                combinations.append(combo)
                if len(combinations) >= max_combinations:
                    break
            if len(combinations) >= max_combinations:
                break

        # Analyze each combination
        results = []
        for combo in combinations:
            analysis = await self._analyze_combination(project_id, combo)
            results.append(analysis)

        return results

    async def _analyze_combination(
        self,
        project_id: str,
        capabilities: tuple[Capability, ...],
    ) -> CapabilityCombination:
        """Analyze a specific combination of capabilities."""
        capability_ids = [c.id for c in capabilities]
        capability_names = [c.name for c in capabilities]

        # Perform LLM analysis
        analysis_result = await self._llm_combination_analysis(capabilities)

        auth_status = self._normalize_enum(
            analysis_result.get("authorization_status"),
            {"permitted", "restricted", "unclear", "prohibited", "requires_review"},
            "unclear")
        perm_level = self._normalize_enum(
            analysis_result.get("permission_level"),
            {"explicitly_permitted", "unclear", "technically_possible_contrary",
             "clearly_prohibited"},
            "unclear")

        # Create combination record
        combination = CapabilityCombination(
            id=str(uuid.uuid4()),
            project_id=project_id,
            capability_ids_json=capability_ids,
            combined_name=str(
                analysis_result.get("combined_name")
                or " + ".join(capability_names))[:300],
            combined_description=str(
                analysis_result.get("combined_description") or "")[:10000],
            expected_outcome=str(
                analysis_result.get("expected_outcome") or "")[:10000],
            technical_feasible=bool(
                analysis_result.get("technical_feasible", False)),
            technical_limitations_json=self._coerce_json(
                analysis_result.get("technical_limitations")),
            required_conditions_json=self._coerce_json(
                analysis_result.get("required_conditions")),
            authorization_status=auth_status,
            applicable_rules_json=self._coerce_json(
                analysis_result.get("applicable_rules")),
            permission_requirements_json=self._coerce_json(
                analysis_result.get("permission_requirements")),
            requires_human_review=bool(
                analysis_result.get("requires_human_review", True)),
            confidence=max(0.0, min(1.0,
                float(analysis_result.get("confidence", 0.5) or 0.5))),
            permission_level=perm_level,
            status="analyzed",
        )
        self._session.add(combination)
        self._session.commit()
        self._session.refresh(combination)
        return combination

    async def _llm_combination_analysis(
        self,
        capabilities: tuple[Capability, ...],
    ) -> dict[str, Any]:
        """Use LLM to analyze capability combination."""
        try:
            provider = get_provider(self._settings)

            # Prepare capability descriptions
            caps_text = "\n".join([
                f"Capability {i+1}: {c.name}\n"
                f"  Description: {c.description}\n"
                f"  Category: {c.category}\n"
                f"  Inputs: {json.dumps(c.inputs_json or {})}\n"
                f"  Outputs: {json.dumps(c.outputs_json or {})}\n"
                f"  Dependencies: {json.dumps(c.dependencies_json or {})}\n"
                f"  Preconditions: {json.dumps(c.preconditions_json or {})}\n"
                f"  Restrictions: {json.dumps(c.restrictions_json or {})}\n"
                f"  Permissions: {json.dumps(c.permissions_json or {})}\n"
                f"  Resources: {json.dumps(c.resources_json or {})}\n"
                f"  Side Effects: {json.dumps(c.side_effects_json or {})}"
                for i, c in enumerate(capabilities)
            ])

            system_prompt = """You are an expert at analyzing combinations of capabilities and systems.

Your task is to analyze how multiple capabilities work together when combined.

For each combination, provide:
1. combined_name: descriptive name for the combination
2. combined_description: what the combination enables
3. expected_outcome: what the combination can achieve
4. technical_feasible: whether it's technically possible (true/false)
5. technical_limitations: any technical limitations or constraints
6. required_conditions: conditions needed for the combination to work
7. authorization_status: permitted/restricted/unclear/prohibited/requires_review
8. applicable_rules: which rules/policies apply
9. permission_requirements: what permissions are needed
10. requires_human_review: whether human review is needed
11. confidence: 0.0-1.0 confidence in the analysis
12. permission_level: explicitly_permitted/unclear/technically_possible_contrary/clearly_prohibited

Consider:
- Whether outputs of one capability can serve as inputs to another
- Whether dependencies are satisfied
- Whether restrictions conflict
- Whether the combination creates emergent capabilities
- Whether side effects are acceptable

Return JSON with the above structure."""

            user_prompt = f"""Analyze this combination of capabilities:

{caps_text}

What new possibilities does this combination enable? Is it technically feasible? What permissions are required? Return JSON."""

            response = await provider.complete(
                task="capability_combination",
                system=system_prompt,
                user=user_prompt,
                max_tokens=4096,
            )

            return json.loads(response.text)

        except ModelProviderError as e:
            logger.error(f"LLM provider error: {e}")
            return self._fallback_combination_analysis(capabilities)
        except Exception as e:
            logger.error(f"Combination analysis error: {e}")
            return self._fallback_combination_analysis(capabilities)

    @staticmethod
    def _coerce_json(value: Any) -> Optional[dict[str, Any]]:
        """Coerce LLM output into a dict for JSON columns."""
        if value is None:
            return None
        if isinstance(value, dict):
            return value
        if isinstance(value, list):
            return {"items": value}
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, dict):
                    return parsed
                if isinstance(parsed, list):
                    return {"items": parsed}
            except (ValueError, TypeError):
                pass
            return {"note": value[:2000]}
        return {"value": str(value)[:2000]}

    @staticmethod
    def _normalize_enum(value: Any, allowed: set[str], default: str) -> str:
        """Map LLM free-text output onto the allowed enum values."""
        if not isinstance(value, str):
            return default
        v = value.strip().lower().replace(" ", "_").replace("-", "_")
        if v in allowed:
            return v
        for a in allowed:
            if a in v or v in a:
                return a
        return default

    def _fallback_combination_analysis(
        self,
        capabilities: tuple[Capability, ...],
    ) -> dict[str, Any]:
        """Fallback analysis when LLM is unavailable."""
        names = [c.name for c in capabilities]
        return {
            "combined_name": " + ".join(names),
            "combined_description": f"Combination of {len(capabilities)} capabilities",
            "expected_outcome": "Combined capability execution",
            "technical_feasible": False,
            "technical_limitations": {"reason": "LLM analysis unavailable"},
            "required_conditions": {"note": "Manual review required"},
            "authorization_status": "requires_review",
            "applicable_rules": [],
            "permission_requirements": ["Manual authorization required"],
            "requires_human_review": True,
            "confidence": 0.3,
            "permission_level": "unclear",
        }

    def create_capability(
        self,
        project_id: str,
        name: str,
        description: str,
        category: str,
        inputs: Optional[dict[str, Any]] = None,
        outputs: Optional[dict[str, Any]] = None,
        dependencies: Optional[dict[str, Any]] = None,
        preconditions: Optional[dict[str, Any]] = None,
        restrictions: Optional[dict[str, Any]] = None,
        permissions: Optional[dict[str, Any]] = None,
        resources: Optional[dict[str, Any]] = None,
        side_effects: Optional[dict[str, Any]] = None,
    ) -> Capability:
        """Create a new capability."""
        capability = Capability(
            id=str(uuid.uuid4()),
            project_id=project_id,
            name=name,
            description=description,
            category=category,
            inputs_json=inputs,
            outputs_json=outputs,
            dependencies_json=dependencies,
            preconditions_json=preconditions,
            restrictions_json=restrictions,
            permissions_json=permissions,
            resources_json=resources,
            side_effects_json=side_effects,
            is_active=True,
        )
        self._session.add(capability)
        self._session.commit()
        self._session.refresh(capability)
        return capability

    def get_capability(self, capability_id: str) -> Optional[Capability]:
        """Get a capability by ID."""
        return self._session.get(Capability, capability_id)

    def list_capabilities(
        self,
        project_id: str,
        category: Optional[str] = None,
        is_active: Optional[bool] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Capability]:
        """List capabilities for a project."""
        query = select(Capability).where(
            Capability.project_id == project_id
        )
        if category:
            query = query.where(Capability.category == category)
        if is_active is not None:
            query = query.where(Capability.is_active == is_active)
        query = query.order_by(Capability.created_at.desc()).limit(limit).offset(offset)
        return list(self._session.scalars(query).all())

    def get_combination(self, combination_id: str) -> Optional[CapabilityCombination]:
        """Get a combination by ID."""
        return self._session.get(CapabilityCombination, combination_id)

    def list_combinations(
        self,
        project_id: str,
        status: Optional[str] = None,
        permission_level: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[CapabilityCombination]:
        """List combinations for a project."""
        query = select(CapabilityCombination).where(
            CapabilityCombination.project_id == project_id
        )
        if status:
            query = query.where(CapabilityCombination.status == status)
        if permission_level:
            query = query.where(CapabilityCombination.permission_level == permission_level)
        query = query.order_by(CapabilityCombination.created_at.desc()).limit(limit).offset(offset)
        return list(self._session.scalars(query).all())

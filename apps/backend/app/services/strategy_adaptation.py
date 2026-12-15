"""Adaptive strategy transformation service.

Transforms strategies from source products to destination products
with explainable modifications and confidence scoring.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any, Optional

from sqlalchemy import select, and_
from sqlalchemy.orm import Session

from app.database.models import (
    StrategyAdaptation,
    StrategyTransfer,
    ReusableKnowledgeItem,
    PortfolioSharePolicy,
    Project,
    Experiment,
)
from app.services.portfolio import PortfolioService
from app.services.semantic_similarity import SemanticSimilarityEngine
from app.core.config import get_settings

logger = logging.getLogger(__name__)


class StrategyAdaptationService:
    """Adaptive strategy transformation service."""

    def __init__(self, session: Session):
        self.session = session
        self.portfolio = PortfolioService(session)
        self.similarity = SemanticSimilarityEngine(session)

    def adapt_strategy(
        self,
        source_project: Project,
        dest_project: Project,
        original_strategy_id: str,
        original_knowledge_id: Optional[str] = None,
    ) -> StrategyAdaptation:
        """Adapt a strategy from source to destination product."""
        # Get or create product comparison
        comparison = self.similarity.get_comparison(source_project.id, dest_project.id)
        if not comparison:
            comparison = self.similarity.compare_products(source_project, dest_project)

        # Get original strategy/knowledge
        original_strategy = self._get_original_strategy(original_strategy_id, source_project.id)
        original_knowledge = None
        if original_knowledge_id:
            original_knowledge = self._get_original_knowledge(original_knowledge_id, source_project.id)

        # Analyze destination product
        dst_profile = self.portfolio.project_profile(dest_project)

        # Identify similarities and differences
        similarities = self._identify_similarities(comparison)
        differences = self._identify_differences(comparison)

        # Identify incompatible assumptions
        incompatible_assumptions = self._identify_incompatible_assumptions(
            original_strategy, dst_profile, comparison
        )

        # Generate destination-specific adaptation
        adapted_strategy = self._generate_adaptation(
            original_strategy, dst_profile, comparison, differences
        )

        # Explain modifications
        adaptation_explanations = self._explain_modifications(
            original_strategy, adapted_strategy, differences
        )

        # Define measurable expected outcomes
        expected_outcomes = self._define_expected_outcomes(
            adapted_strategy, dst_profile, comparison
        )

        # Record uncertainty
        uncertainty_notes = self._record_uncertainty(
            comparison, incompatible_assumptions, original_knowledge
        )

        # Calculate transfer confidence
        transfer_confidence = self._calculate_transfer_confidence(
            comparison, original_strategy, original_knowledge, dst_profile
        )

        # Classify transfer
        classification = self._classify_transfer(
            transfer_confidence, comparison, incompatible_assumptions
        )

        # Create adaptation record
        adaptation = StrategyAdaptation(
            source_project_id=source_project.id,
            dest_project_id=dest_project.id,
            original_strategy_id=original_strategy_id,
            original_knowledge_id=original_knowledge_id,
            adapted_strategy_json=adapted_strategy,
            adaptation_explanations_json=adaptation_explanations,
            incompatible_assumptions_json=incompatible_assumptions,
            expected_outcomes_json=expected_outcomes,
            uncertainty_notes_json=uncertainty_notes,
            transfer_confidence=transfer_confidence,
            confidence_factors_json={
                "similarity_score": float(comparison.overall_similarity),
                "confidence": float(comparison.confidence),
                "incompatibility_count": len(incompatible_assumptions),
            },
            transfer_classification=classification,
            status="draft",
            version=1,
        )

        self.session.add(adaptation)
        self.session.commit()
        return adaptation

    def _get_original_strategy(self, strategy_id: str, project_id: str) -> dict:
        """Get original strategy details."""
        # Try to get from ReusableKnowledgeItem first
        knowledge = self.session.execute(
            select(ReusableKnowledgeItem).where(
                and_(
                    ReusableKnowledgeItem.id == strategy_id,
                    ReusableKnowledgeItem.source_project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if knowledge:
            self._assert_knowledge_shareable(knowledge, project_id)
            return {
                "id": knowledge.id,
                "type": "knowledge_item",
                "title": knowledge.title,
                "pattern": knowledge.pattern,
                "confidence": float(knowledge.confidence),
                "evidence": knowledge.evidence_json,
            }

        # Try StrategyTransfer
        transfer = self.session.execute(
            select(StrategyTransfer).where(
                and_(
                    StrategyTransfer.id == strategy_id,
                    StrategyTransfer.source_project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if transfer:
            if transfer.status != "approved":
                raise ValueError(
                    f"Strategy transfer {transfer.id} is "
                    f"'{transfer.status}'; only 'approved' transfers "
                    "may seed an adaptation")
            return {
                "id": transfer.id,
                "type": "strategy_transfer",
                "suitability": float(transfer.suitability),
                "recommendation": transfer.recommendation_json,
                "evidence": transfer.evidence_json,
            }

        raise ValueError(f"Original strategy {strategy_id} not found")

    def _get_original_knowledge(self, knowledge_id: str, project_id: str) -> Optional[ReusableKnowledgeItem]:
        """Get original knowledge item."""
        item = self.session.execute(
            select(ReusableKnowledgeItem).where(
                and_(
                    ReusableKnowledgeItem.id == knowledge_id,
                    ReusableKnowledgeItem.source_project_id == project_id,
                )
            )
        ).scalar_one_or_none()
        if item is not None:
            self._assert_knowledge_shareable(item, project_id)
        return item

    def _assert_knowledge_shareable(
        self, item: ReusableKnowledgeItem, source_project_id: str
    ) -> None:
        """Enforce the Stage 15.2 cross-project boundary on adapt sources.

        Only 'validated' knowledge items whose SOURCE project's share
        policy explicitly permits the item's kind may seed an adaptation —
        the same gate ``KnowledgeService.discover`` applies. Proposed,
        rejected or deprecated items, and kinds not covered by an enabled
        share policy, never cross project boundaries.
        """
        if item.status != "validated":
            raise ValueError(
                f"Knowledge item {item.id} is '{item.status}'; only "
                "'validated' knowledge may cross project boundaries")
        from app.services.knowledge import _KIND_TO_SHARE
        share_kind = _KIND_TO_SHARE.get(item.kind)
        policy = self.session.scalar(
            select(PortfolioSharePolicy).where(
                PortfolioSharePolicy.project_id == source_project_id
            )
        )
        if (
            policy is None
            or not policy.enabled
            or share_kind not in (policy.share_kinds or [])
        ):
            raise ValueError(
                f"Source project share policy does not permit sharing "
                f"'{item.kind}' knowledge across projects")

    def _identify_similarities(self, comparison: ProductComparison) -> list[str]:
        """Identify similarities between products."""
        similarities = []

        if comparison.business_model_score >= 0.7:
            similarities.append("similar_business_model")
        if comparison.industry_score >= 0.7:
            similarities.append("similar_industry")
        if comparison.audience_score >= 0.7:
            similarities.append("similar_audience")
        if comparison.goals_score >= 0.6:
            similarities.append("similar_goals")
        if comparison.channels_score >= 0.6:
            similarities.append("similar_channels")

        return similarities

    def _identify_differences(self, comparison: ProductComparison) -> list[str]:
        """Identify differences between products."""
        differences = []

        if comparison.business_model_score < 0.5:
            differences.append("different_business_model")
        if comparison.industry_score < 0.5:
            differences.append("different_industry")
        if comparison.audience_score < 0.5:
            differences.append("different_audience")
        if comparison.goals_score < 0.5:
            differences.append("different_goals")
        if comparison.channels_score < 0.5:
            differences.append("different_channels")
        if comparison.pricing_score < 0.5:
            differences.append("different_pricing")
        if comparison.constraints_score < 0.5:
            differences.append("different_constraints")
        if comparison.capabilities_score < 0.5:
            differences.append("different_capabilities")

        return differences

    def _identify_incompatible_assumptions(
        self, original_strategy: dict, dst_profile: dict, comparison: ProductComparison
    ) -> list[dict]:
        """Identify assumptions that may not apply to destination."""
        incompatible = []

        # Check business model assumptions
        if comparison.business_model_score < 0.3:
            incompatible.append({
                "assumption": "same_business_model",
                "reason": "Business models are significantly different",
                "impact": "high",
                "evidence": comparison.dimension_details_json.get("business_model", {}),
            })

        # Check audience assumptions
        if comparison.audience_score < 0.3:
            incompatible.append({
                "assumption": "same_target_audience",
                "reason": "Target audiences are significantly different",
                "impact": "high",
                "evidence": comparison.dimension_details_json.get("audience", {}),
            })

        # Check channel assumptions
        if comparison.channels_score < 0.3:
            incompatible.append({
                "assumption": "same_acquisition_channels",
                "reason": "Available channels differ significantly",
                "impact": "medium",
                "evidence": comparison.dimension_details_json.get("channels", {}),
            })

        # Check pricing assumptions
        if comparison.pricing_score < 0.3:
            incompatible.append({
                "assumption": "same_pricing_model",
                "reason": "Pricing models are incompatible",
                "impact": "medium",
                "evidence": comparison.dimension_details_json.get("pricing", {}),
            })

        # Check constraint assumptions
        if comparison.constraints_score < 0.3:
            incompatible.append({
                "assumption": "same_operational_constraints",
                "reason": "Operational constraints are incompatible",
                "impact": "high",
                "evidence": comparison.dimension_details_json.get("constraints", {}),
            })

        return incompatible

    def _generate_adaptation(
        self,
        original_strategy: dict,
        dst_profile: dict,
        comparison: ProductComparison,
        differences: list[str],
    ) -> dict:
        """Generate destination-specific adaptation."""
        # Start with original strategy
        adapted = {
            "original_strategy_id": original_strategy.get("id"),
            "original_type": original_strategy.get("type"),
            "adapted_components": [],
            "modifications": [],
            "preserved_elements": [],
        }

        # Extract original components
        original_components = self._extract_original_components(original_strategy)

        # Adapt each component
        for component in original_components:
            adapted_component = self._adapt_component(
                component, dst_profile, comparison, differences
            )
            adapted["adapted_components"].append(adapted_component)

            # Track modifications
            if adapted_component.get("modified"):
                adapted["modifications"].append({
                    "component": component.get("name"),
                    "original": component.get("value"),
                    "adapted": adapted_component.get("value"),
                    "reason": adapted_component.get("modification_reason"),
                })
            else:
                adapted["preserved_elements"].append(component.get("name"))

        # Add destination-specific context
        adapted["destination_context"] = {
            "business_model": dst_profile.get("business_model", {}).get("value"),
            "target_audience": dst_profile.get("target_audience", {}).get("value"),
            "product_category": dst_profile.get("product_category"),
        }

        return adapted

    def _extract_original_components(self, original_strategy: dict) -> list[dict]:
        """Extract components from original strategy."""
        components = []

        if original_strategy.get("type") == "knowledge_item":
            # Extract from knowledge pattern
            pattern = original_strategy.get("pattern", "")
            components.append({
                "name": "pattern",
                "value": pattern,
                "type": "strategy_pattern",
            })
        elif original_strategy.get("type") == "strategy_transfer":
            # Extract from transfer recommendation
            recommendation = original_strategy.get("recommendation", {})
            if recommendation:
                for item in recommendation.get("components", []):
                    components.append({
                        "name": item.get("reusable", "unknown"),
                        "value": item.get("adaptation", ""),
                        "type": "transfer_component",
                    })

        return components

    def _adapt_component(
        self,
        component: dict,
        dst_profile: dict,
        comparison: ProductComparison,
        differences: list[str],
    ) -> dict:
        """Adapt a single component for destination."""
        adapted = component.copy()
        adapted["modified"] = False
        adapted["modification_reason"] = None

        # Adapt based on differences
        if "different_business_model" in differences:
            adapted["value"] = self._adapt_for_business_model(
                adapted["value"], dst_profile
            )
            adapted["modified"] = True
            adapted["modification_reason"] = "Adapted for different business model"

        if "different_audience" in differences:
            adapted["value"] = self._adapt_for_audience(
                adapted["value"], dst_profile
            )
            adapted["modified"] = True
            adapted["modification_reason"] = "Adapted for different target audience"

        if "different_channels" in differences:
            adapted["value"] = self._adapt_for_channels(
                adapted["value"], dst_profile
            )
            adapted["modified"] = True
            adapted["modification_reason"] = "Adapted for different acquisition channels"

        return adapted

    def _adapt_for_business_model(self, value: str, dst_profile: dict) -> str:
        """Adapt component for business model."""
        dst_model = dst_profile.get("business_model", {}).get("value", "")
        return f"{value} (adapted for {dst_model} model)"

    def _adapt_for_audience(self, value: str, dst_profile: dict) -> str:
        """Adapt component for target audience."""
        dst_audience = dst_profile.get("target_audience", {}).get("value", "")
        return f"{value} (targeting {dst_audience})"

    def _adapt_for_channels(self, value: str, dst_profile: dict) -> str:
        """Adapt component for channels."""
        dst_integrations = dst_profile.get("integrations", [])
        channel_names = [i.get("name", "") for i in dst_integrations[:3]]
        channels = ", ".join(channel_names) if channel_names else "available channels"
        return f"{value} (using {channels})"

    def _explain_modifications(
        self, original: dict, adapted: dict, differences: list[str]
    ) -> dict:
        """Explain all modifications made."""
        explanations = {
            "total_modifications": len(adapted.get("modifications", [])),
            "preserved_elements": len(adapted.get("preserved_elements", [])),
            "modification_details": adapted.get("modifications", []),
            "difference_factors": differences,
        }

        return explanations

    def _define_expected_outcomes(
        self, adapted: dict, dst_profile: dict, comparison: ProductComparison
    ) -> dict:
        """Define measurable expected outcomes."""
        # Base expected outcomes on similarity
        similarity = float(comparison.overall_similarity)

        outcomes = {
            "label": "ESTIMATE — not measured",
            "confidence": similarity,
            "expected_metrics": [],
            "success_criteria": [],
            "risks": [],
        }

        # Generate expected metrics based on adaptation
        if adapted.get("adapted_components"):
            outcomes["expected_metrics"].append({
                "metric": "adaptation_success_rate",
                "target": similarity * 0.8,
                "unit": "ratio",
            })

        # Add success criteria
        if similarity >= 0.7:
            outcomes["success_criteria"].append("High similarity suggests good transfer potential")
        elif similarity >= 0.5:
            outcomes["success_criteria"].append("Moderate similarity requires careful validation")
        else:
            outcomes["success_criteria"].append("Low similarity suggests high risk")

        # Add risks
        if comparison.incompatibility_indicators_json:
            for inc in comparison.incompatibility_indicators_json:
                outcomes["risks"].append(inc.get("description", "Unknown risk"))

        return outcomes

    def _record_uncertainty(
        self,
        comparison: ProductComparison,
        incompatible_assumptions: list,
        original_knowledge: Optional[ReusableKnowledgeItem],
    ) -> dict:
        """Record uncertainty in the adaptation."""
        uncertainties = {
            "similarity_uncertainty": 1.0 - float(comparison.confidence),
            "incompatibility_risk": len(incompatible_assumptions) * 0.2,
            "evidence_quality": "high" if original_knowledge and original_knowledge.evidence_json else "low",
            "notes": [],
        }

        if incompatible_assumptions:
            uncertainties["notes"].append(
                f"{len(incompatible_assumptions)} incompatible assumptions identified"
            )

        if not original_knowledge or not original_knowledge.evidence_json:
            uncertainties["notes"].append("Limited evidence for original strategy")

        if float(comparison.confidence) < 0.5:
            uncertainties["notes"].append("Low confidence in product comparison")

        return uncertainties

    def _calculate_transfer_confidence(
        self,
        comparison: ProductComparison,
        original_strategy: dict,
        original_knowledge: Optional[ReusableKnowledgeItem],
        dst_profile: dict,
    ) -> float:
        """Calculate transfer confidence score."""
        confidence = 0.0

        # Similarity contribution (40%)
        similarity_score = float(comparison.overall_similarity)
        confidence += similarity_score * 0.4

        # Comparison confidence (20%)
        comparison_confidence = float(comparison.confidence)
        confidence += comparison_confidence * 0.2

        # Evidence quality (20%)
        evidence_quality = 0.0
        if original_knowledge and original_knowledge.evidence_json:
            evidence_quality = 0.8
        elif original_strategy.get("evidence"):
            evidence_quality = 0.6
        else:
            evidence_quality = 0.3
        confidence += evidence_quality * 0.2

        # Destination completeness (20%)
        missing_info = comparison.missing_information_json or {}
        total_missing = len(missing_info.get("destination", []))
        completeness = max(0.0, 1.0 - (total_missing * 0.1))
        confidence += completeness * 0.2

        return min(0.95, confidence)

    def _classify_transfer(
        self,
        confidence: float,
        comparison: ProductComparison,
        incompatible_assumptions: list,
    ) -> str:
        """Classify transfer decision."""
        if confidence >= 0.8 and not incompatible_assumptions:
            return "suitable_for_recommendation"
        elif confidence >= 0.6 and len(incompatible_assumptions) <= 1:
            return "eligible_for_controlled_experiment"
        elif confidence >= 0.4:
            return "requires_human_review"
        elif confidence >= 0.2:
            return "insufficient_evidence"
        else:
            return "incompatible"

    def get_adaptation(
        self, adaptation_id: str, project_id: str
    ) -> Optional[StrategyAdaptation]:
        """Get an adaptation."""
        return self.session.execute(
            select(StrategyAdaptation).where(
                and_(
                    StrategyAdaptation.id == adaptation_id,
                    StrategyAdaptation.dest_project_id == project_id,
                )
            )
        ).scalar_one_or_none()

    def list_adaptations(
        self, project_id: str, status: Optional[str] = None, limit: int = 100
    ) -> list[StrategyAdaptation]:
        """List adaptations for a project."""
        query = select(StrategyAdaptation).where(
            StrategyAdaptation.dest_project_id == project_id
        )

        if status:
            query = query.where(StrategyAdaptation.status == status)

        return list(
            self.session.execute(
                query.order_by(StrategyAdaptation.created_at.desc()).limit(limit)
            ).scalars().all()
        )

    def approve_adaptation(
        self, adaptation_id: str, project_id: str, approved_by: str
    ) -> StrategyAdaptation:
        """Approve an adaptation."""
        adaptation = self.get_adaptation(adaptation_id, project_id)
        if not adaptation:
            raise ValueError(f"Adaptation {adaptation_id} not found")

        if adaptation.transfer_classification == "incompatible":
            raise ValueError("Cannot approve incompatible adaptation")

        adaptation.status = "approved"
        self.session.commit()
        return adaptation

    def create_experiment_for_adaptation(
        self, adaptation_id: str, project_id: str
    ) -> Experiment:
        """Create an experiment for an approved adaptation."""
        adaptation = self.get_adaptation(adaptation_id, project_id)
        if not adaptation:
            raise ValueError(f"Adaptation {adaptation_id} not found")

        if adaptation.status != "approved":
            raise ValueError("Adaptation must be approved before creating experiment")

        # Create experiment
        experiment = Experiment(
            project_id=project_id,
            strategy_id=adaptation.original_strategy_id,
            name=f"Transfer Experiment: {adaptation.id[:8]}",
            hypothesis=f"Adapted strategy will perform with {adaptation.transfer_confidence:.2f} confidence",
            success_criteria_json=adaptation.expected_outcomes_json,
            status="draft",
        )

        self.session.add(experiment)
        self.session.flush()

        # Link experiment to adaptation
        adaptation.experiment_id = experiment.id
        adaptation.status = "testing"

        self.session.commit()
        return experiment

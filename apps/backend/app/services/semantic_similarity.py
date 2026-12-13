"""Semantic similarity engine for cross-product comparison.

Compares products across multiple dimensions with explainable scoring.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any, Optional

from sqlalchemy import select, and_, or_
from sqlalchemy.orm import Session

from app.database.models import (
    ProductComparison,
    Project,
    ReusableKnowledgeItem,
)
from app.services.portfolio import PortfolioService
from app.core.config import get_settings

logger = logging.getLogger(__name__)


class SemanticSimilarityEngine:
    """Semantic similarity engine for product comparison."""

    def __init__(self, session: Session):
        self.session = session
        self.portfolio = PortfolioService(session)

    def compare_products(
        self, source_project: Project, dest_project: Project
    ) -> ProductComparison:
        """Compare two products across multiple dimensions."""
        # Get project profiles
        src_profile = self.portfolio.project_profile(source_project)
        dst_profile = self.portfolio.project_profile(dest_project)

        # Calculate dimension scores
        dimensions = {
            "business_model": self._compare_business_model(src_profile, dst_profile),
            "industry": self._compare_industry(source_project, dest_project),
            "audience": self._compare_audience(src_profile, dst_profile),
            "goals": self._compare_goals(src_profile, dst_profile),
            "channels": self._compare_channels(src_profile, dst_profile),
            "pricing": self._compare_pricing(src_profile, dst_profile),
            "constraints": self._compare_constraints(src_profile, dst_profile),
            "capabilities": self._compare_capabilities(src_profile, dst_profile),
        }

        # Calculate overall similarity
        overall = self._calculate_overall_similarity(dimensions)

        # Identify missing information
        missing = self._identify_missing_information(src_profile, dst_profile)

        # Identify incompatibility indicators
        incompatibilities = self._identify_incompatibilities(dimensions, src_profile, dst_profile)

        # Calculate confidence
        confidence = self._calculate_confidence(dimensions, missing, incompatibilities)

        # Create comparison record
        comparison = ProductComparison(
            source_project_id=source_project.id,
            dest_project_id=dest_project.id,
            overall_similarity=overall,
            business_model_score=dimensions["business_model"]["score"],
            industry_score=dimensions["industry"]["score"],
            audience_score=dimensions["audience"]["score"],
            goals_score=dimensions["goals"]["score"],
            channels_score=dimensions["channels"]["score"],
            pricing_score=dimensions["pricing"]["score"],
            constraints_score=dimensions["constraints"]["score"],
            capabilities_score=dimensions["capabilities"]["score"],
            dimension_details_json=dimensions,
            evidence_json={
                "source_profile": src_profile,
                "dest_profile": dst_profile,
            },
            missing_information_json=missing,
            incompatibility_indicators_json=incompatibilities,
            confidence=confidence,
            status="completed",
        )

        self.session.add(comparison)
        self.session.commit()
        return comparison

    def _compare_business_model(self, src: dict, dst: dict) -> dict:
        """Compare business models."""
        src_model = src.get("business_model", {}).get("value", "unknown")
        dst_model = dst.get("business_model", {}).get("value", "unknown")

        if src_model == "unknown" or dst_model == "unknown":
            score = 0.3
            note = "business model unknown"
        elif src_model == dst_model:
            score = 1.0
            note = f"both {src_model}"
        else:
            # Check for related models
            related_models = self._get_related_models(src_model, dst_model)
            if related_models:
                score = 0.6
                note = f"related models: {src_model} vs {dst_model}"
            else:
                score = 0.1
                note = f"different models: {src_model} vs {dst_model}"

        return {
            "score": score,
            "source": src_model,
            "destination": dst_model,
            "note": note,
            "evidence": f"Source model: {src_model}, Dest model: {dst_model}",
        }

    def _compare_industry(self, src: Project, dst: Project) -> dict:
        """Compare industries/categories."""
        src_category = (src.category or "unknown").lower()
        dst_category = (dst.category or "unknown").lower()

        if src_category == "unknown" or dst_category == "unknown":
            score = 0.3
            note = "category unknown"
        elif src_category == dst_category:
            score = 1.0
            note = f"both {src_category}"
        else:
            # Check for related categories
            related = self._get_related_categories(src_category, dst_category)
            if related:
                score = 0.6
                note = f"related categories: {src_category} vs {dst_category}"
            else:
                score = 0.2
                note = f"different categories: {src_category} vs {dst_category}"

        return {
            "score": score,
            "source": src_category,
            "destination": dst_category,
            "note": note,
            "evidence": f"Source category: {src_category}, Dest category: {dst_category}",
        }

    def _compare_audience(self, src: dict, dst: dict) -> dict:
        """Compare target audiences."""
        src_audience = src.get("target_audience", {}).get("value", "")
        dst_audience = dst.get("target_audience", {}).get("value", "")

        if not src_audience or not dst_audience:
            score = 0.3
            note = "audience missing"
        elif src_audience.lower() == dst_audience.lower():
            score = 1.0
            note = "identical audience"
        else:
            # Calculate similarity based on word overlap
            src_words = set(src_audience.lower().split())
            dst_words = set(dst_audience.lower().split())
            overlap = len(src_words & dst_words)
            total = len(src_words | dst_words)

            if total > 0:
                similarity = overlap / total
                score = min(0.8, 0.3 + similarity * 0.5)
            else:
                score = 0.3

            note = f"audience similarity: {score:.2f}"

        return {
            "score": score,
            "source": src_audience,
            "destination": dst_audience,
            "note": note,
            "evidence": f"Source audience: {src_audience}, Dest audience: {dst_audience}",
        }

    def _compare_goals(self, src: dict, dst: dict) -> dict:
        """Compare growth objectives."""
        src_goals = src.get("growth_objectives", [])
        dst_goals = dst.get("growth_objectives", [])

        if not src_goals or not dst_goals:
            score = 0.3
            note = "goals missing"
        else:
            # Compare goal metrics
            src_metrics = {g.get("metric_name", "") for g in src_goals}
            dst_metrics = {g.get("metric_name", "") for g in dst_goals}

            overlap = len(src_metrics & dst_metrics)
            total = len(src_metrics | dst_metrics)

            if total > 0:
                similarity = overlap / total
                score = min(0.9, 0.4 + similarity * 0.5)
            else:
                score = 0.3

            note = f"goal metric overlap: {overlap}/{total}"

        return {
            "score": score,
            "source_count": len(src_goals),
            "destination_count": len(dst_goals),
            "note": note,
            "evidence": f"Source goals: {len(src_goals)}, Dest goals: {len(dst_goals)}",
        }

    def _compare_channels(self, src: dict, dst: dict) -> dict:
        """Compare acquisition channels."""
        src_integrations = src.get("integrations", [])
        dst_integrations = dst.get("integrations", [])

        if not src_integrations or not dst_integrations:
            score = 0.3
            note = "channels missing"
        else:
            # Compare integration types
            src_types = {i.get("adapter_type", "") for i in src_integrations}
            dst_types = {i.get("adapter_type", "") for i in dst_integrations}

            overlap = len(src_types & dst_types)
            total = len(src_types | dst_types)

            if total > 0:
                similarity = overlap / total
                score = min(0.9, 0.4 + similarity * 0.5)
            else:
                score = 0.2

            note = f"channel overlap: {overlap}/{total}"

        return {
            "score": score,
            "source_count": len(src_integrations),
            "destination_count": len(dst_integrations),
            "note": note,
            "evidence": f"Source integrations: {len(src_integrations)}, Dest: {len(dst_integrations)}",
        }

    def _compare_pricing(self, src: dict, dst: dict) -> dict:
        """Compare pricing models."""
        src_pricing = src.get("business_model", {}).get("value", "")
        dst_pricing = dst.get("business_model", {}).get("value", "")

        # Extract pricing hints from business model
        src_pricing_hints = self._extract_pricing_hints(src_pricing)
        dst_pricing_hints = self._extract_pricing_hints(dst_pricing)

        if not src_pricing_hints or not dst_pricing_hints:
            score = 0.3
            note = "pricing unknown"
        else:
            overlap = len(src_pricing_hints & dst_pricing_hints)
            total = len(src_pricing_hints | dst_pricing_hints)

            if total > 0:
                similarity = overlap / total
                score = min(0.8, 0.3 + similarity * 0.5)
            else:
                score = 0.2

            note = f"pricing similarity: {score:.2f}"

        return {
            "score": score,
            "source_hints": list(src_pricing_hints),
            "destination_hints": list(dst_pricing_hints),
            "note": note,
            "evidence": f"Source pricing: {src_pricing}, Dest pricing: {dst_pricing}",
        }

    def _compare_constraints(self, src: dict, dst: dict) -> dict:
        """Compare operational constraints."""
        src_constraints = src.get("operational_constraints", {})
        dst_constraints = dst.get("operational_constraints", {})

        # Compare key constraints
        factors = []

        # Budget comparison
        src_budget = src_constraints.get("budget", {})
        dst_budget = dst_constraints.get("budget", {})
        if src_budget and dst_budget:
            src_limit = src_budget.get("daily_limit", 0)
            dst_limit = dst_budget.get("daily_limit", 0)
            if src_limit > 0 and dst_limit > 0:
                ratio = min(src_limit, dst_limit) / max(src_limit, dst_limit)
                factors.append(("budget", ratio))

        # Rate limit comparison
        src_rate = src_constraints.get("min_integration_rate_limit_per_minute", 0)
        dst_rate = dst_constraints.get("min_integration_rate_limit_per_minute", 0)
        if src_rate > 0 and dst_rate > 0:
            ratio = min(src_rate, dst_rate) / max(src_rate, dst_rate)
            factors.append(("rate_limit", ratio))

        # Autonomy level comparison
        src_autonomy = src_constraints.get("autonomy_level", 0)
        dst_autonomy = dst_constraints.get("autonomy_level", 0)
        if src_autonomy and dst_autonomy:
            ratio = min(src_autonomy, dst_autonomy) / max(src_autonomy, dst_autonomy)
            factors.append(("autonomy", ratio))

        if not factors:
            score = 0.3
            note = "constraints unknown"
        else:
            avg_score = sum(score for _, score in factors) / len(factors)
            score = min(0.9, 0.4 + avg_score * 0.5)
            note = f"constraint compatibility: {score:.2f}"

        return {
            "score": score,
            "factors": {name: score for name, score in factors},
            "note": note,
            "evidence": f"Source constraints: {src_constraints}, Dest: {dst_constraints}",
        }

    def _compare_capabilities(self, src: dict, dst: dict) -> dict:
        """Compare technical capabilities."""
        src_caps = src.get("autonomous_capabilities", {})
        dst_caps = dst.get("autonomous_capabilities", {})

        src_loops = len(src_caps.get("loops", []))
        dst_loops = len(dst_caps.get("loops", []))

        if src_loops == 0 or dst_loops == 0:
            score = 0.3
            note = "capabilities missing"
        else:
            # Compare loop counts and types
            src_loop_types = {lp.get("name", "") for lp in src_caps.get("loops", [])}
            dst_loop_types = {lp.get("name", "") for lp in dst_caps.get("loops", [])}

            overlap = len(src_loop_types & dst_loop_types)
            total = len(src_loop_types | dst_loop_types)

            if total > 0:
                similarity = overlap / total
                score = min(0.9, 0.4 + similarity * 0.5)
            else:
                score = 0.3

            note = f"capability overlap: {overlap}/{total}"

        return {
            "score": score,
            "source_loops": src_loops,
            "destination_loops": dst_loops,
            "note": note,
            "evidence": f"Source loops: {src_loops}, Dest loops: {dst_loops}",
        }

    def _calculate_overall_similarity(self, dimensions: dict) -> float:
        """Calculate overall similarity score."""
        weights = {
            "business_model": 0.2,
            "industry": 0.15,
            "audience": 0.15,
            "goals": 0.1,
            "channels": 0.1,
            "pricing": 0.1,
            "constraints": 0.1,
            "capabilities": 0.1,
        }

        total = sum(dimensions[k]["score"] * w for k, w in weights.items())
        return round(total, 3)

    def _identify_missing_information(self, src: dict, dst: dict) -> dict:
        """Identify missing information in both profiles."""
        missing = {
            "source": [],
            "destination": [],
        }

        # Check source profile
        if not src.get("business_model", {}).get("value"):
            missing["source"].append("business_model")
        if not src.get("target_audience", {}).get("value"):
            missing["source"].append("target_audience")
        if not src.get("growth_objectives"):
            missing["source"].append("growth_objectives")
        if not src.get("integrations"):
            missing["source"].append("integrations")

        # Check destination profile
        if not dst.get("business_model", {}).get("value"):
            missing["destination"].append("business_model")
        if not dst.get("target_audience", {}).get("value"):
            missing["destination"].append("target_audience")
        if not dst.get("growth_objectives"):
            missing["destination"].append("growth_objectives")
        if not dst.get("integrations"):
            missing["destination"].append("integrations")

        return missing

    def _identify_incompatibilities(
        self, dimensions: dict, src: dict, dst: dict
    ) -> list[dict]:
        """Identify incompatibility indicators."""
        incompatibilities = []

        # Check for severe mismatches
        if dimensions["business_model"]["score"] < 0.2:
            incompatibilities.append({
                "type": "business_model_mismatch",
                "severity": "high",
                "description": "Fundamentally different business models",
                "evidence": dimensions["business_model"]["evidence"],
            })

        if dimensions["industry"]["score"] < 0.2:
            incompatibilities.append({
                "type": "industry_mismatch",
                "severity": "medium",
                "description": "Different industry categories",
                "evidence": dimensions["industry"]["evidence"],
            })

        if dimensions["audience"]["score"] < 0.3:
            incompatibilities.append({
                "type": "audience_mismatch",
                "severity": "high",
                "description": "Significantly different target audiences",
                "evidence": dimensions["audience"]["evidence"],
            })

        if dimensions["constraints"]["score"] < 0.3:
            incompatibilities.append({
                "type": "constraint_mismatch",
                "severity": "medium",
                "description": "Incompatible operational constraints",
                "evidence": dimensions["constraints"]["evidence"],
            })

        return incompatibilities

    def _calculate_confidence(
        self, dimensions: dict, missing: dict, incompatibilities: list
    ) -> float:
        """Calculate confidence in the comparison."""
        confidence = 0.5

        # More complete data = higher confidence
        total_missing = len(missing["source"]) + len(missing["destination"])
        if total_missing == 0:
            confidence += 0.2
        elif total_missing <= 2:
            confidence += 0.1

        # Fewer incompatibilities = higher confidence
        if not incompatibilities:
            confidence += 0.2
        elif len(incompatibilities) == 1:
            confidence += 0.1

        # High similarity in key dimensions = higher confidence
        key_dimensions = ["business_model", "industry", "audience"]
        high_similarity = sum(
            1 for dim in key_dimensions if dimensions[dim]["score"] >= 0.7
        )
        confidence += high_similarity * 0.05

        return min(0.95, confidence)

    def _get_related_models(self, model1: str, model2: str) -> bool:
        """Check if two business models are related."""
        if not model1 or not model2:
            return False

        related_pairs = [
            ("saas", "subscription"),
            ("b2b", "b2b_saas"),
            ("consumer", "freemium"),
            ("marketplace", "platform"),
        ]

        for m1, m2 in related_pairs:
            if (m1 in model1 and m2 in model2) or (m2 in model1 and m1 in model2):
                return True
        return False

    def _get_related_categories(self, cat1: str, cat2: str) -> bool:
        """Check if two categories are related."""
        if not cat1 or not cat2:
            return False

        related_pairs = [
            ("saas", "software"),
            ("mobile_app", "app"),
            ("ecommerce", "retail"),
            ("marketplace", "platform"),
        ]

        for c1, c2 in related_pairs:
            if (c1 in cat1 and c2 in cat2) or (c2 in cat1 and c1 in cat2):
                return True
        return False

    def _extract_pricing_hints(self, business_model: str) -> set:
        """Extract pricing hints from business model."""
        hints = set()
        if not business_model:
            return hints

        model_lower = business_model.lower()

        if "subscription" in model_lower or "saas" in model_lower:
            hints.add("subscription")
        if "freemium" in model_lower:
            hints.add("freemium")
        if "marketplace" in model_lower:
            hints.add("commission")
        if "ecommerce" in model_lower or "retail" in model_lower:
            hints.add("transaction")
        if "service" in model_lower:
            hints.add("service_fee")

        return hints

    def get_comparison(
        self, source_project_id: str, dest_project_id: str
    ) -> Optional[ProductComparison]:
        """Get an existing comparison."""
        return self.session.execute(
            select(ProductComparison).where(
                and_(
                    ProductComparison.source_project_id == source_project_id,
                    ProductComparison.dest_project_id == dest_project_id,
                )
            )
        ).scalar_one_or_none()

    def list_comparisons(
        self, project_id: str, limit: int = 100
    ) -> list[ProductComparison]:
        """List comparisons for a project."""
        return list(
            self.session.execute(
                select(ProductComparison)
                .where(
                    or_(
                        ProductComparison.source_project_id == project_id,
                        ProductComparison.dest_project_id == project_id,
                    )
                )
                .order_by(ProductComparison.created_at.desc())
                .limit(limit)
            ).scalars().all()
        )

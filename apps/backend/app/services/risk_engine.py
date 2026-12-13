"""Risk assessment engine for autonomous actions.

Evaluates actions across multiple dimensions to produce explainable
risk scores and classifications. Risk scores never override hard
restrictions.
"""

from __future__ import annotations

from typing import Any, Optional
from dataclasses import dataclass
from enum import Enum


class RiskLevel(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ActionCategory(Enum):
    RESEARCH = "research"
    ANALYSIS = "analysis"
    PLANNING = "planning"
    INTERNAL_OPS = "internal_ops"
    EXTERNAL_ACTION = "external_action"
    FINANCIAL = "financial"
    DESTRUCTIVE = "destructive"
    COMMUNICATION = "communication"
    DATA_ACCESS = "data_access"
    SYSTEM_MODIFICATION = "system_modification"


@dataclass
class RiskFactor:
    """Individual risk factor assessment."""
    name: str
    score: float  # 0.0 to 1.0
    weight: float  # 0.0 to 1.0
    explanation: str
    evidence: list[str]


@dataclass
class RiskAssessment:
    """Complete risk assessment result."""
    action_type: str
    action_category: str
    overall_score: float  # 0.0 to 1.0
    classification: RiskLevel
    factors: list[RiskFactor]
    explanation: str
    requires_approval: bool
    approval_reason: Optional[str]
    hard_restrictions: list[str]


class RiskEngine:
    """Deterministic risk assessment engine."""

    # Base risk scores by action category
    CATEGORY_BASE_RISK = {
        ActionCategory.RESEARCH: 0.1,
        ActionCategory.ANALYSIS: 0.15,
        ActionCategory.PLANNING: 0.2,
        ActionCategory.INTERNAL_OPS: 0.25,
        ActionCategory.EXTERNAL_ACTION: 0.6,
        ActionCategory.FINANCIAL: 0.8,
        ActionCategory.DESTRUCTIVE: 0.9,
        ActionCategory.COMMUNICATION: 0.5,
        ActionCategory.DATA_ACCESS: 0.4,
        ActionCategory.SYSTEM_MODIFICATION: 0.7,
    }

    # Risk factor weights
    WEIGHTS = {
        "external_impact": 0.25,
        "reversibility": 0.20,
        "financial_exposure": 0.20,
        "data_sensitivity": 0.15,
        "permission_confidence": 0.10,
        "target_authorization": 0.10,
    }

    # Hard restrictions that always require approval regardless of score
    HARD_RESTRICTIONS = {
        "spend_money",
        "purchase_advertising",
        "publish_public_content",
        "send_bulk_messages",
        "contact_customers",
        "modify_production_systems",
        "delete_user_data",
        "change_account_security",
        "create_paid_subscription",
        "external_api_call",
        "financial_transaction",
        "destructive_operation",
    }

    def assess_risk(
        self,
        action_type: str,
        action_category: str,
        action_description: str,
        action_payload: Optional[dict[str, Any]] = None,
        project_context: Optional[dict[str, Any]] = None,
    ) -> RiskAssessment:
        """Assess risk for an action.

        Args:
            action_type: Type of action (e.g., "send_email", "query_database")
            action_category: Category (research, analysis, external_action, etc.)
            action_description: Human-readable description
            action_payload: Action parameters
            project_context: Project-specific context

        Returns:
            RiskAssessment with score, classification, and factors
        """
        action_payload = action_payload or {}
        project_context = project_context or {}

        # Determine category
        try:
            category = ActionCategory(action_category)
        except ValueError:
            category = ActionCategory.INTERNAL_OPS

        # Calculate base risk
        base_risk = self.CATEGORY_BASE_RISK.get(category, 0.5)

        # Assess individual factors
        factors = self._assess_factors(
            action_type, category, action_payload, project_context
        )

        # Calculate weighted score
        weighted_score = base_risk
        for factor in factors:
            weighted_score += factor.score * factor.weight * 0.1  # Scale down factor impact

        # Normalize to 0-1
        overall_score = min(max(weighted_score, 0.0), 1.0)

        # Classify risk
        classification = self._classify_risk(overall_score, category)

        # Check hard restrictions
        hard_restrictions = self._check_hard_restrictions(action_type, action_payload)

        # Determine if approval required
        requires_approval = (
            classification in [RiskLevel.HIGH, RiskLevel.CRITICAL]
            or len(hard_restrictions) > 0
            or category in [
                ActionCategory.EXTERNAL_ACTION,
                ActionCategory.FINANCIAL,
                ActionCategory.DESTRUCTIVE,
                ActionCategory.COMMUNICATION,
            ]
        )

        # Generate explanation
        explanation = self._generate_explanation(
            action_type, category, overall_score, classification, factors, hard_restrictions
        )

        approval_reason = None
        if requires_approval:
            if hard_restrictions:
                approval_reason = f"Hard restriction: {', '.join(hard_restrictions)}"
            elif classification in [RiskLevel.HIGH, RiskLevel.CRITICAL]:
                approval_reason = f"High risk classification ({classification.value})"
            else:
                approval_reason = f"Category {category.value} requires approval"

        return RiskAssessment(
            action_type=action_type,
            action_category=action_category,
            overall_score=overall_score,
            classification=classification,
            factors=factors,
            explanation=explanation,
            requires_approval=requires_approval,
            approval_reason=approval_reason,
            hard_restrictions=hard_restrictions,
        )

    def _assess_factors(
        self,
        action_type: str,
        category: ActionCategory,
        payload: dict[str, Any],
        context: dict[str, Any],
    ) -> list[RiskFactor]:
        """Assess individual risk factors."""
        factors = []

        # External impact
        external_impact_score = self._assess_external_impact(category, payload)
        factors.append(RiskFactor(
            name="external_impact",
            score=external_impact_score,
            weight=self.WEIGHTS["external_impact"],
            explanation=self._explain_external_impact(category, payload),
            evidence=[f"category={category.value}", f"action_type={action_type}"],
        ))

        # Reversibility
        reversibility_score = self._assess_reversibility(category, payload)
        factors.append(RiskFactor(
            name="reversibility",
            score=reversibility_score,
            weight=self.WEIGHTS["reversibility"],
            explanation=self._explain_reversibility(category, payload),
            evidence=[f"action_type={action_type}"],
        ))

        # Financial exposure
        financial_score = self._assess_financial_exposure(payload, context)
        factors.append(RiskFactor(
            name="financial_exposure",
            score=financial_score,
            weight=self.WEIGHTS["financial_exposure"],
            explanation=self._explain_financial_exposure(payload, context),
            evidence=[f"payload_keys={list(payload.keys())}"],
        ))

        # Data sensitivity
        data_score = self._assess_data_sensitivity(category, payload)
        factors.append(RiskFactor(
            name="data_sensitivity",
            score=data_score,
            weight=self.WEIGHTS["data_sensitivity"],
            explanation=self._explain_data_sensitivity(category, payload),
            evidence=[f"category={category.value}"],
        ))

        # Permission confidence
        permission_score = self._assess_permission_confidence(context)
        factors.append(RiskFactor(
            name="permission_confidence",
            score=permission_score,
            weight=self.WEIGHTS["permission_confidence"],
            explanation=self._explain_permission_confidence(context),
            evidence=[f"context_keys={list(context.keys())}"],
        ))

        # Target authorization
        target_score = self._assess_target_authorization(payload, context)
        factors.append(RiskFactor(
            name="target_authorization",
            score=target_score,
            weight=self.WEIGHTS["target_authorization"],
            explanation=self._explain_target_authorization(payload, context),
            evidence=[f"payload_keys={list(payload.keys())}"],
        ))

        return factors

    def _assess_external_impact(self, category: ActionCategory, payload: dict) -> float:
        """Assess external impact score (0=internal, 1=external)."""
        if category in [ActionCategory.EXTERNAL_ACTION, ActionCategory.COMMUNICATION]:
            return 0.9
        if category == ActionCategory.FINANCIAL:
            return 0.8
        if category == ActionCategory.DATA_ACCESS:
            return 0.6
        return 0.1

    def _assess_reversibility(self, category: ActionCategory, payload: dict) -> float:
        """Assess reversibility score (0=reversible, 1=irreversible)."""
        if category == ActionCategory.DESTRUCTIVE:
            return 1.0
        if category == ActionCategory.FINANCIAL:
            return 0.8
        if category == ActionCategory.EXTERNAL_ACTION:
            return 0.7
        if category == ActionCategory.COMMUNICATION:
            return 0.6
        return 0.2

    def _assess_financial_exposure(self, payload: dict, context: dict) -> float:
        """Assess financial exposure score."""
        # Check for explicit cost indicators
        cost_keys = ["cost", "amount", "price", "budget", "spend"]
        for key in cost_keys:
            if key in payload:
                try:
                    amount = float(payload[key])
                    if amount > 0:
                        return min(amount / 1000.0, 1.0)  # Normalize to 0-1
                except (ValueError, TypeError):
                    pass
        return 0.1

    def _assess_data_sensitivity(self, category: ActionCategory, payload: dict) -> float:
        """Assess data sensitivity score."""
        sensitive_categories = [
            ActionCategory.DATA_ACCESS,
            ActionCategory.EXTERNAL_ACTION,
            ActionCategory.COMMUNICATION,
        ]
        if category in sensitive_categories:
            return 0.7
        if category == ActionCategory.SYSTEM_MODIFICATION:
            return 0.5
        return 0.2

    def _assess_permission_confidence(self, context: dict) -> float:
        """Assess permission confidence score."""
        # Higher score = less confident = higher risk
        confidence = context.get("permission_confidence", 0.5)
        return 1.0 - confidence  # Invert: low confidence = high risk

    def _assess_target_authorization(self, payload: dict, context: dict) -> float:
        """Assess target authorization score."""
        # Check if target is explicitly authorized
        if context.get("target_authorized", False):
            return 0.1
        # Check for external targets
        external_indicators = ["url", "endpoint", "target", "recipient", "email"]
        for key in external_indicators:
            if key in payload:
                return 0.8
        return 0.3

    def _classify_risk(self, score: float, category: ActionCategory) -> RiskLevel:
        """Classify risk based on score and category."""
        # Category-based minimums
        if category in [ActionCategory.FINANCIAL, ActionCategory.DESTRUCTIVE]:
            if score >= 0.7:
                return RiskLevel.CRITICAL
            if score >= 0.5:
                return RiskLevel.HIGH
        elif category in [ActionCategory.EXTERNAL_ACTION, ActionCategory.COMMUNICATION]:
            if score >= 0.8:
                return RiskLevel.CRITICAL
            if score >= 0.6:
                return RiskLevel.HIGH
            if score >= 0.4:
                return RiskLevel.MEDIUM
        else:
            if score >= 0.8:
                return RiskLevel.CRITICAL
            if score >= 0.6:
                return RiskLevel.HIGH
            if score >= 0.4:
                return RiskLevel.MEDIUM
        return RiskLevel.LOW

    def _check_hard_restrictions(self, action_type: str, payload: dict) -> list[str]:
        """Check for hard restrictions that always require approval."""
        restrictions = []
        action_type_lower = action_type.lower()

        # Check action type against hard restrictions
        for restriction in self.HARD_RESTRICTIONS:
            if restriction in action_type_lower:
                restrictions.append(restriction)

        # Check payload for financial indicators
        cost_keys = ["cost", "amount", "price", "budget", "spend", "payment"]
        for key in cost_keys:
            if key in payload:
                try:
                    amount = float(payload[key])
                    if amount > 0:
                        restrictions.append("financial_transaction")
                        break
                except (ValueError, TypeError):
                    pass

        # Check for external communication
        comm_keys = ["email", "message", "notification", "webhook", "api_call"]
        for key in comm_keys:
            if key in payload:
                restrictions.append("external_communication")
                break

        # Check for destructive operations
        destructive_keys = ["delete", "remove", "destroy", "drop", "truncate"]
        for key in destructive_keys:
            if key in action_type_lower:
                restrictions.append("destructive_operation")
                break

        return list(set(restrictions))  # Remove duplicates

    def _generate_explanation(
        self,
        action_type: str,
        category: ActionCategory,
        score: float,
        classification: RiskLevel,
        factors: list[RiskFactor],
        hard_restrictions: list[str],
    ) -> str:
        """Generate human-readable explanation."""
        parts = [
            f"Action '{action_type}' in category '{category.value}'",
            f"Overall risk score: {score:.2f} ({classification.value})",
        ]

        if hard_restrictions:
            parts.append(f"Hard restrictions: {', '.join(hard_restrictions)}")

        # Top risk factors
        top_factors = sorted(factors, key=lambda f: f.score * f.weight, reverse=True)[:3]
        if top_factors:
            parts.append("Top risk factors:")
            for factor in top_factors:
                parts.append(f"  - {factor.name}: {factor.explanation}")

        return ". ".join(parts)

    def _explain_external_impact(self, category: ActionCategory, payload: dict) -> str:
        if category in [ActionCategory.EXTERNAL_ACTION, ActionCategory.COMMUNICATION]:
            return "Action affects external systems or communications"
        if category == ActionCategory.FINANCIAL:
            return "Financial transaction with external parties"
        return "Action is primarily internal"

    def _explain_reversibility(self, category: ActionCategory, payload: dict) -> str:
        if category == ActionCategory.DESTRUCTIVE:
            return "Destructive operation - difficult to reverse"
        if category == ActionCategory.FINANCIAL:
            return "Financial transaction - limited reversibility"
        if category == ActionCategory.EXTERNAL_ACTION:
            return "External action - may have lasting effects"
        return "Action can be easily reversed"

    def _explain_financial_exposure(self, payload: dict, context: dict) -> str:
        cost_keys = ["cost", "amount", "price", "budget", "spend"]
        for key in cost_keys:
            if key in payload:
                try:
                    amount = float(payload[key])
                    return f"Estimated cost: ${amount:.2f}"
                except (ValueError, TypeError):
                    pass
        return "No direct financial cost identified"

    def _explain_data_sensitivity(self, category: ActionCategory, payload: dict) -> str:
        if category == ActionCategory.DATA_ACCESS:
            return "Accesses potentially sensitive data"
        if category == ActionCategory.COMMUNICATION:
            return "Involves external communication"
        return "Limited data sensitivity"

    def _explain_permission_confidence(self, context: dict) -> str:
        confidence = context.get("permission_confidence", 0.5)
        if confidence < 0.3:
            return "Low permission confidence - requires careful review"
        elif confidence < 0.7:
            return "Medium permission confidence"
        return "High permission confidence"

    def _explain_target_authorization(self, payload: dict, context: dict) -> str:
        if context.get("target_authorized", False):
            return "Target is explicitly authorized"
        external_indicators = ["url", "endpoint", "target", "recipient", "email"]
        for key in external_indicators:
            if key in payload:
                return f"External target ({key}) not explicitly authorized"
        return "Internal target - authorization assumed"

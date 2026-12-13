"""Tests for Stage 16: Advanced Autonomy & Permission Intelligence."""

import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock, patch

from app.services.risk_engine import RiskEngine, RiskLevel, ActionCategory
from app.services.resource_governor import ResourceGovernor
from app.services.autonomy import AutonomyService
from app.database.models import (
    AutonomyConfig,
    AutonomyDecision,
    ApprovalRequest,
    ResourceReservation,
    Project,
)


class TestRiskEngine:
    """Test risk assessment engine."""

    def setup_method(self):
        self.engine = RiskEngine()

    def test_low_risk_internal_action(self):
        """Internal research action should be low risk."""
        assessment = self.engine.assess_risk(
            action_type="analyze_data",
            action_category="analysis",
            action_description="Analyze internal data",
            action_payload={"query": "SELECT * FROM users"},
            project_context={"permission_confidence": 0.9},
        )
        assert assessment.overall_score < 0.5
        assert assessment.classification == RiskLevel.LOW
        assert not assessment.requires_approval

    def test_high_risk_financial_action(self):
        """Financial transaction should be high risk."""
        assessment = self.engine.assess_risk(
            action_type="make_payment",
            action_category="financial",
            action_description="Process payment",
            action_payload={"amount": 1000.0, "recipient": "vendor"},
            project_context={"permission_confidence": 0.5},
        )
        assert assessment.overall_score > 0.5
        assert assessment.classification in [RiskLevel.HIGH, RiskLevel.CRITICAL]
        assert assessment.requires_approval
        assert len(assessment.hard_restrictions) > 0

    def test_external_communication_requires_approval(self):
        """External communication should require approval."""
        assessment = self.engine.assess_risk(
            action_type="send_email",
            action_category="communication",
            action_description="Send email to customer",
            action_payload={"to": "customer@example.com", "subject": "Update"},
            project_context={"permission_confidence": 0.7},
        )
        assert assessment.requires_approval
        assert assessment.classification in [RiskLevel.MEDIUM, RiskLevel.HIGH]

    def test_destructive_operation_is_critical(self):
        """Destructive operation should be critical risk."""
        assessment = self.engine.assess_risk(
            action_type="delete_database",
            action_category="destructive",
            action_description="Delete all user data",
            action_payload={"table": "users", "confirm": True},
            project_context={"permission_confidence": 0.3},
        )
        assert assessment.classification == RiskLevel.CRITICAL
        assert assessment.requires_approval
        assert "destructive_operation" in assessment.hard_restrictions

    def test_risk_factors_are_explainable(self):
        """Risk assessment should include explainable factors."""
        assessment = self.engine.assess_risk(
            action_type="test_action",
            action_category="internal_ops",
            action_description="Test action",
            action_payload={},
            project_context={},
        )
        assert len(assessment.factors) > 0
        for factor in assessment.factors:
            assert factor.name
            assert factor.explanation
            assert factor.evidence


class TestResourceGovernor:
    """Test resource governor."""

    def setup_method(self):
        self.mock_session = Mock()
        self.governor = ResourceGovernor(self.mock_session)

    def test_autonomy_level_determination(self):
        """Test autonomy level determination with most restrictive wins."""
        # Mock config
        config = Mock()
        config.global_level = "B"
        config.action_levels_json = {"research": "A", "external_action": "C"}
        config.action_overrides_json = {"send_email": "C"}

        self.mock_session.scalar.return_value = config

        # Test global level
        level = self.governor.get_autonomy_level("proj1", "unknown", "unknown")
        assert level == "B"

        # Test category level (more restrictive)
        level = self.governor.get_autonomy_level("proj1", "test", "external_action")
        assert level == "C"

        # Test override
        level = self.governor.get_autonomy_level("proj1", "send_email", "communication")
        assert level == "C"

    def test_budget_check(self):
        """Test budget checking."""
        config = Mock()
        config.daily_budget_usd = 100.0
        config.monthly_budget_usd = 1000.0

        self.mock_session.scalar.return_value = config
        self.mock_session.execute.return_value.scalar.return_value = 50.0

        # Should allow within budget
        allowed, reason = self.governor.check_budget("proj1", 30.0, "daily")
        assert allowed

        # Should deny exceeding budget
        self.mock_session.execute.return_value.scalar.return_value = 80.0
        allowed, reason = self.governor.check_budget("proj1", 30.0, "daily")
        assert not allowed
        assert "daily_budget_exceeded" in reason

    def test_resource_reservation_idempotency(self):
        """Test resource reservation is idempotent."""
        existing = Mock()
        existing.idempotency_key = "test-key"

        self.mock_session.scalar.return_value = existing

        reservation, error = self.governor.reserve_resource(
            project_id="proj1",
            decision_id="dec1",
            resource_type="budget",
            amount=10.0,
            unit="USD",
            idempotency_key="test-key",
        )
        assert reservation == existing
        assert error is None


class TestAutonomyService:
    """Test autonomy decision service."""

    def setup_method(self):
        self.mock_session = Mock()
        self.service = AutonomyService(self.mock_session)

    def test_level_a_autonomous_action(self):
        """Level A should allow internal actions without approval."""
        # Mock config with Level A
        config = Mock()
        config.global_level = "A"
        config.action_levels_json = {}
        config.action_overrides_json = {}
        config.daily_budget_usd = None
        config.monthly_budget_usd = None
        config.max_concurrent_actions = 5
        config.max_actions_per_hour = 100

        self.mock_session.scalar.return_value = config

        # Mock risk assessment for low-risk action
        with patch.object(self.service._risk_engine, 'assess_risk') as mock_risk:
            mock_risk.return_value = Mock(
                overall_score=0.1,
                classification=RiskLevel.LOW,
                requires_approval=False,
                factors=[],
                hard_restrictions=[],
                explanation="Low risk internal action",
                approval_reason=None,
            )

            decision = self.service.request_action(
                project_id="proj1",
                requesting_agent="test-agent",
                action_type="analyze_data",
                action_category="analysis",
                action_description="Analyze internal data",
                action_payload={"query": "SELECT * FROM users"},
            )

            assert decision.decision == "approved"
            assert decision.autonomy_level == "A"

    def test_level_c_requires_approval(self):
        """Level C should require approval for all actions."""
        config = Mock()
        config.global_level = "C"
        config.action_levels_json = {}
        config.action_overrides_json = {}

        self.mock_session.scalar.return_value = config

        with patch.object(self.service._risk_engine, 'assess_risk') as mock_risk:
            mock_risk.return_value = Mock(
                overall_score=0.3,
                classification=RiskLevel.LOW,
                requires_approval=False,
                factors=[],
                hard_restrictions=[],
                explanation="Low risk",
                approval_reason=None,
            )

            decision = self.service.request_action(
                project_id="proj1",
                requesting_agent="test-agent",
                action_type="internal_task",
                action_category="internal_ops",
                action_description="Internal task",
                action_payload={},
            )

            assert decision.decision == "pending_approval"
            assert decision.autonomy_level == "C"

    def test_high_risk_requires_approval(self):
        """High risk actions should require approval regardless of level."""
        config = Mock()
        config.global_level = "B"
        config.action_levels_json = {}
        config.action_overrides_json = {}

        self.mock_session.scalar.return_value = config

        with patch.object(self.service._risk_engine, 'assess_risk') as mock_risk:
            mock_risk.return_value = Mock(
                overall_score=0.8,
                classification=RiskLevel.HIGH,
                requires_approval=True,
                factors=[],
                hard_restrictions=["external_communication"],
                explanation="High risk external action",
                approval_reason="External communication",
            )

            decision = self.service.request_action(
                project_id="proj1",
                requesting_agent="test-agent",
                action_type="send_notification",
                action_category="communication",
                action_description="Send notification",
                action_payload={"channel": "email"},
            )

            assert decision.decision == "pending_approval"
            assert decision.risk_classification == "high"

    def test_approval_workflow(self):
        """Test approval workflow."""
        # Create simple objects for testing
        class MockApproval:
            def __init__(self):
                self.id = "app1"
                self.status = "pending"
                self.decision_id = "dec1"
                self.approval_version = 1

        class MockDecision:
            def __init__(self):
                self.id = "dec1"
                self.project_id = "proj1"
                self.decision = "pending_approval"
                self.approval_id = "app1"
                self.action_payload_json = {}
                self.estimated_cost = None
                self.action_type = "test"
                self.action_description = "test"
                self.requesting_agent = "test"
                self.action_category = "test"
                self.risk_score = 0.5
                self.risk_classification = "medium"
                self.risk_factors_json = {}
                self.autonomy_level = "B"
                self.authorization_reason = "test"
                self.technical_feasible = True
                self.technical_notes = "test"
                self.authorized = True
                self.approval_status = "pending"
                self.resource_reservation_id = None
                self.actual_cost = None
                self.execution_status = None
                self.execution_result_json = None
                self.execution_error = None
                self.decision_reason = ""
                self.decided_at = datetime.now(timezone.utc)
                self.executed_at = None
                self.completed_at = None
                self.created_at = datetime.now(timezone.utc)
                self.updated_at = datetime.now(timezone.utc)

        decision = MockDecision()
        approval = MockApproval()

        # Mock session.scalar to return approval for ApprovalRequest queries
        def mock_scalar(query):
            # Check if it's an ApprovalRequest query
            if hasattr(query, 'column_descriptions'):
                desc = query.column_descriptions[0]
                if desc.get('entity') == ApprovalRequest:
                    return approval
            return decision

        self.mock_session.scalar.side_effect = mock_scalar
        self.mock_session.get.side_effect = lambda model, id: {
            AutonomyDecision: decision,
            ApprovalRequest: approval,
        }.get(model)

        # Approve
        result = self.service.approve_decision("dec1", "approver", "Looks good")
        assert result.decision == "approved"
        assert result.approval_status == "approved"

    def test_rejection_workflow(self):
        """Test rejection workflow."""
        class MockApproval:
            def __init__(self):
                self.id = "app1"
                self.status = "pending"
                self.decision_id = "dec1"
                self.approval_version = 1

        class MockDecision:
            def __init__(self):
                self.id = "dec1"
                self.project_id = "proj1"
                self.decision = "pending_approval"
                self.approval_id = "app1"
                self.action_payload_json = {}
                self.estimated_cost = None
                self.action_type = "test"
                self.action_description = "test"
                self.requesting_agent = "test"
                self.action_category = "test"
                self.risk_score = 0.5
                self.risk_classification = "medium"
                self.risk_factors_json = {}
                self.autonomy_level = "B"
                self.authorization_reason = "test"
                self.technical_feasible = True
                self.technical_notes = "test"
                self.authorized = True
                self.approval_status = "pending"
                self.resource_reservation_id = None
                self.actual_cost = None
                self.execution_status = None
                self.execution_result_json = None
                self.execution_error = None
                self.decision_reason = ""
                self.decided_at = datetime.now(timezone.utc)
                self.executed_at = None
                self.completed_at = None
                self.created_at = datetime.now(timezone.utc)
                self.updated_at = datetime.now(timezone.utc)

        decision = MockDecision()
        approval = MockApproval()

        # Mock session.scalar to return approval for ApprovalRequest queries
        def mock_scalar(query):
            # Check if it's an ApprovalRequest query
            if hasattr(query, 'column_descriptions'):
                desc = query.column_descriptions[0]
                if desc.get('entity') == ApprovalRequest:
                    return approval
            return decision

        self.mock_session.scalar.side_effect = mock_scalar
        self.mock_session.get.side_effect = lambda model, id: {
            AutonomyDecision: decision,
            ApprovalRequest: approval,
        }.get(model)

        # Reject
        result = self.service.reject_decision("dec1", "rejector", "Too risky")
        assert result.decision == "denied"
        assert result.approval_status == "rejected"

    def test_execution_workflow(self):
        """Test execution workflow."""
        decision = Mock()
        decision.id = "dec1"
        decision.project_id = "proj1"
        decision.decision = "approved"
        decision.approval_id = None
        decision.execution_status = None
        decision.resource_reservation_id = None

        self.mock_session.get.return_value = decision

        # Execute
        result = self.service.execute_decision("dec1", "executor")
        assert result.execution_status == "completed"
        assert result.decision == "executed"


class TestIntegration:
    """Integration tests for autonomy system."""

    def test_end_to_end_autonomous_flow(self):
        """Test complete autonomous decision flow."""
        # This would be an integration test with real database
        # For now, just verify the components work together
        engine = RiskEngine()
        assessment = engine.assess_risk(
            action_type="internal_analysis",
            action_category="analysis",
            action_description="Analyze data",
            action_payload={"data": "internal"},
            project_context={"permission_confidence": 0.9},
        )
        assert assessment.overall_score < 0.5
        assert not assessment.requires_approval

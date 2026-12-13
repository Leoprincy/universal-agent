"""Tests for Stage 17: Advanced Boundary & Loophole Intelligence."""

import pytest
from datetime import datetime, timezone
from unittest.mock import Mock, patch, AsyncMock

from app.services.policy_analyzer import PolicyAnalyzer
from app.services.adversarial import AdversarialReasoner
from app.services.capability_combiner import CapabilityCombiner
from app.database.models import (
    PolicyDocument,
    ExtractedRule,
    Capability,
    CapabilityCombination,
    AdversarialAnalysis,
)


class TestPolicyAnalyzer:
    """Test policy document analysis."""

    def setup_method(self):
        self.mock_session = Mock()
        self.mock_settings = Mock()
        self.analyzer = PolicyAnalyzer(self.mock_session, self.mock_settings)

    def test_create_document(self):
        """Test creating a policy document."""
        document = self.analyzer.create_document(
            project_id="proj1",
            title="Test Policy",
            content_text="This is a test policy.",
            document_type="policy",
        )
        assert document.title == "Test Policy"
        assert document.document_type == "policy"
        assert document.analysis_status == "pending"

    def test_extract_rules_basic(self):
        """Test basic rule extraction."""
        content = """
        Users must not share their passwords.
        Administrators shall review access logs monthly.
        The system may be used for internal purposes only.
        If a user violates these terms, access may be revoked.
        """
        document = Mock()
        document.id = "doc1"
        document.project_id = "proj1"

        rules = self.analyzer._extract_rules_basic(content, document)
        assert len(rules) > 0
        assert any(r["rule_type"] == "restriction" for r in rules)
        assert any(r["rule_type"] == "rule" for r in rules)

    def test_classify_rule_type(self):
        """Test rule type classification."""
        assert self.analyzer._classify_rule_type("Users must not do X") == "restriction"
        assert self.analyzer._classify_rule_type("System shall require Y") == "rule"
        assert self.analyzer._classify_rule_type("Users may access Z") == "permission_req"
        assert self.analyzer._classify_rule_type("If condition, then action") == "condition"

    def test_calculate_ambiguity(self):
        """Test ambiguity calculation."""
        clear_text = "Users must not share passwords."
        ambiguous_text = "Users should use reasonable security measures."

        assert self.analyzer._calculate_ambiguity(clear_text) < 0.3
        # The ambiguous text has 'reasonable' which should trigger ambiguity
        assert self.analyzer._calculate_ambiguity(ambiguous_text) >= 0.2

    def test_detect_ambiguities(self):
        """Test ambiguity detection."""
        rules = [
            {"rule_type": "restriction", "statement": "Must not do X", "original_text": "must not do X", "ambiguity_score": 0.2},
            {"rule_type": "permission_req", "statement": "May do X", "original_text": "may do X", "ambiguity_score": 0.3},
            {"rule_type": "rule", "statement": "Should do Y", "original_text": "should do Y", "ambiguity_score": 0.6},
        ]

        ambiguities = self.analyzer._detect_ambiguities("test content", rules)
        assert len(ambiguities) > 0
        assert any(a["type"] == "contradiction" for a in ambiguities)


class TestAdversarialReasoner:
    """Test adversarial reasoning."""

    def setup_method(self):
        self.mock_session = Mock()
        self.mock_settings = Mock()
        self.reasoner = AdversarialReasoner(self.mock_session, self.mock_settings)

    def test_alternative_interpretations(self):
        """Test alternative interpretation analysis."""
        import asyncio

        document = Mock()
        document.id = "doc1"
        document.project_id = "proj1"
        document.title = "Test Policy"
        document.document_type = "policy"

        rules = [Mock() for _ in range(5)]
        for i, rule in enumerate(rules):
            rule.rule_type = "rule"
            rule.statement = f"Rule {i}"
            rule.confidence = 0.8
            rule.ambiguity_score = 0.3

        self.mock_session.get.return_value = document
        self.mock_session.scalars.return_value.all.return_value = rules

        with patch.object(self.reasoner, '_alternative_interpretations') as mock_analysis:
            mock_analysis.return_value = {
                "interpretations": [{"original": "test", "alternative": "test2"}],
                "confidence": 0.7,
                "contradictions_found": 0,
                "ambiguities_found": 1,
                "requires_review": False,
            }

            analysis = asyncio.run(self.reasoner.analyze_document("doc1", "alternative_interpretation"))
            assert analysis.analysis_type == "alternative_interpretation"
            assert analysis.confidence == 0.7

    def test_fallback_analysis(self):
        """Test fallback analysis when LLM unavailable."""
        rules = [Mock() for _ in range(3)]
        for rule in rules:
            rule.ambiguity_score = 0.6
            rule.confidence = 0.5

        result = self.reasoner._fallback_analysis("alternative_interpretation", rules)
        assert result["confidence"] == 0.3
        assert result["ambiguities_found"] == 3
        assert result["requires_review"] == True


class TestCapabilityCombiner:
    """Test capability combination analysis."""

    def setup_method(self):
        self.mock_session = Mock()
        self.mock_settings = Mock()
        self.combiner = CapabilityCombiner(self.mock_session, self.mock_settings)

    def test_create_capability(self):
        """Test creating a capability."""
        capability = self.combiner.create_capability(
            project_id="proj1",
            name="Test Capability",
            description="A test capability",
            category="test",
            inputs={"param1": "value1"},
            outputs={"result": "output"},
        )
        assert capability.name == "Test Capability"
        assert capability.category == "test"
        assert capability.is_active == True

    def test_analyze_combinations(self):
        """Test combination analysis."""
        import asyncio

        # Mock capabilities
        cap1 = Mock()
        cap1.id = "cap1"
        cap1.name = "Capability 1"
        cap1.description = "First capability"
        cap1.category = "test"
        cap1.inputs_json = {}
        cap1.outputs_json = {}
        cap1.dependencies_json = {}
        cap1.preconditions_json = {}
        cap1.restrictions_json = {}
        cap1.permissions_json = {}
        cap1.resources_json = {}
        cap1.side_effects_json = {}

        cap2 = Mock()
        cap2.id = "cap2"
        cap2.name = "Capability 2"
        cap2.description = "Second capability"
        cap2.category = "test"
        cap2.inputs_json = {}
        cap2.outputs_json = {}
        cap2.dependencies_json = {}
        cap2.preconditions_json = {}
        cap2.restrictions_json = {}
        cap2.permissions_json = {}
        cap2.resources_json = {}
        cap2.side_effects_json = {}

        self.mock_session.scalars.return_value.all.return_value = [cap1, cap2]

        with patch.object(self.combiner, '_llm_combination_analysis') as mock_llm:
            mock_llm.return_value = {
                "combined_name": "Capability 1 + Capability 2",
                "combined_description": "Combined capability",
                "expected_outcome": "Enhanced capability",
                "technical_feasible": True,
                "technical_limitations": {},
                "required_conditions": {},
                "authorization_status": "permitted",
                "applicable_rules": [],
                "permission_requirements": [],
                "requires_human_review": False,
                "confidence": 0.8,
                "permission_level": "explicitly_permitted",
            }

            combinations = asyncio.run(self.combiner.analyze_combinations("proj1", max_combinations=5))
            assert len(combinations) > 0
            assert combinations[0].combined_name == "Capability 1 + Capability 2"

    def test_fallback_combination_analysis(self):
        """Test fallback combination analysis."""
        cap1 = Mock()
        cap1.name = "Cap1"
        cap2 = Mock()
        cap2.name = "Cap2"

        result = self.combiner._fallback_combination_analysis((cap1, cap2))
        assert result["combined_name"] == "Cap1 + Cap2"
        assert result["technical_feasible"] == False
        assert result["requires_human_review"] == True


class TestIntegration:
    """Integration tests for boundary intelligence."""

    def test_end_to_end_document_analysis(self):
        """Test complete document analysis flow."""
        # This would be an integration test with real database
        # For now, verify components work together
        analyzer = PolicyAnalyzer(Mock(), Mock())
        reasoner = AdversarialReasoner(Mock(), Mock())
        combiner = CapabilityCombiner(Mock(), Mock())

        # Verify all components are instantiated
        assert analyzer is not None
        assert reasoner is not None
        assert combiner is not None

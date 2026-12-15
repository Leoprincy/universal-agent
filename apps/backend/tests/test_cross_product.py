"""Tests for adaptive cross-product learning system."""

from __future__ import annotations

import asyncio
import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.models import (
    Base,
    Project,
    PortfolioSharePolicy,
    ReusableKnowledgeItem,
    ProductComparison,
    StrategyAdaptation,
    TransferOutcome,
    TransferLearning,
)
from app.services.semantic_similarity import SemanticSimilarityEngine
from app.services.strategy_adaptation import StrategyAdaptationService
from app.services.transfer_learning import TransferLearningService


@pytest.fixture
def db_session():
    """Create an in-memory database session for testing."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture
def sample_projects(db_session):
    """Create sample projects for testing."""
    src_project = Project(
        id="src-project-1",
        name="Source SaaS Product",
        slug="source-saas-product",
        category="saas",
        description="B2B SaaS platform",
    )
    dst_project = Project(
        id="dst-project-1",
        name="Destination E-commerce Product",
        slug="destination-ecommerce-product",
        category="ecommerce",
        description="B2C e-commerce platform",
    )

    db_session.add_all([src_project, dst_project])
    db_session.commit()
    return src_project, dst_project


@pytest.fixture
def sample_knowledge(db_session, sample_projects):
    """Create sample knowledge item for testing."""
    src_project, _ = sample_projects

    # Cross-project boundary: source project must share 'learning' kind
    db_session.add(PortfolioSharePolicy(
        project_id=src_project.id, enabled=True,
        share_kinds=["learning"]))

    knowledge = ReusableKnowledgeItem(
        id="knowledge-1",
        source_project_id=src_project.id,
        kind="learning",
        title="Email onboarding sequence",
        pattern="Send 5-email onboarding sequence over 14 days",
        context_tags=["email", "onboarding", "saas"],
        status="validated",
        confidence=0.85,
        dedup_key="email-onboarding-seq",
        evidence_json={
            "source": "customer_data",
            "sample_size": 100,
        },
        provenance_json={"extracted_by": "deterministic"},
    )

    db_session.add(knowledge)
    db_session.commit()
    return knowledge


class TestSemanticSimilarity:
    """Tests for semantic similarity engine."""

    def test_compare_products_creates_comparison(self, db_session, sample_projects):
        """Test that product comparison creates a record."""
        src_project, dst_project = sample_projects
        engine = SemanticSimilarityEngine(db_session)

        comparison = engine.compare_products(src_project, dst_project)

        assert comparison.id is not None
        assert comparison.source_project_id == src_project.id
        assert comparison.dest_project_id == dst_project.id
        assert 0.0 <= comparison.overall_similarity <= 1.0
        assert 0.0 <= comparison.confidence <= 1.0
        assert comparison.status == "completed"

    def test_comparison_has_dimension_scores(self, db_session, sample_projects):
        """Test that comparison includes all dimension scores."""
        src_project, dst_project = sample_projects
        engine = SemanticSimilarityEngine(db_session)

        comparison = engine.compare_products(src_project, dst_project)

        assert comparison.business_model_score is not None
        assert comparison.industry_score is not None
        assert comparison.audience_score is not None
        assert comparison.goals_score is not None
        assert comparison.channels_score is not None
        assert comparison.pricing_score is not None
        assert comparison.constraints_score is not None
        assert comparison.capabilities_score is not None

    def test_comparison_identifies_missing_info(self, db_session, sample_projects):
        """Test that comparison identifies missing information."""
        src_project, dst_project = sample_projects
        engine = SemanticSimilarityEngine(db_session)

        comparison = engine.compare_products(src_project, dst_project)

        assert comparison.missing_information_json is not None
        assert "source" in comparison.missing_information_json
        assert "destination" in comparison.missing_information_json

    def test_identical_products_high_similarity(self, db_session, sample_projects):
        """Test that identical products have high similarity."""
        src_project, dst_project = sample_projects
        # Make them identical
        dst_project.category = src_project.category
        dst_project.description = src_project.description
        db_session.commit()

        engine = SemanticSimilarityEngine(db_session)
        comparison = engine.compare_products(src_project, dst_project)

        assert comparison.overall_similarity > 0.5

    def test_different_products_lower_similarity(self, db_session, sample_projects):
        """Test that different products have lower similarity."""
        src_project, dst_project = sample_projects
        # Make them very different
        src_project.category = "saas"
        dst_project.category = "ecommerce"
        db_session.commit()

        engine = SemanticSimilarityEngine(db_session)
        comparison = engine.compare_products(src_project, dst_project)

        assert comparison.overall_similarity < 0.8


class TestStrategyAdaptation:
    """Tests for strategy adaptation service."""

    def test_adapt_strategy_creates_adaptation(
        self, db_session, sample_projects, sample_knowledge
    ):
        """Test that strategy adaptation creates a record."""
        src_project, dst_project = sample_projects
        service = StrategyAdaptationService(db_session)

        adaptation = service.adapt_strategy(
            src_project,
            dst_project,
            sample_knowledge.id,
        )

        assert adaptation.id is not None
        assert adaptation.source_project_id == src_project.id
        assert adaptation.dest_project_id == dst_project.id
        assert adaptation.original_strategy_id == sample_knowledge.id
        assert 0.0 <= adaptation.transfer_confidence <= 1.0
        assert adaptation.transfer_classification in [
            "suitable_for_recommendation",
            "eligible_for_controlled_experiment",
            "requires_human_review",
            "incompatible",
            "insufficient_evidence",
        ]
        assert adaptation.status == "draft"
        assert adaptation.version == 1

    def test_adaptation_has_explanations(self, db_session, sample_projects, sample_knowledge):
        """Test that adaptation includes explanations."""
        src_project, dst_project = sample_projects
        service = StrategyAdaptationService(db_session)

        adaptation = service.adapt_strategy(
            src_project,
            dst_project,
            sample_knowledge.id,
        )

        assert adaptation.adaptation_explanations_json is not None
        assert "total_modifications" in adaptation.adaptation_explanations_json

    def test_adaptation_has_expected_outcomes(self, db_session, sample_projects, sample_knowledge):
        """Test that adaptation includes expected outcomes."""
        src_project, dst_project = sample_projects
        service = StrategyAdaptationService(db_session)

        adaptation = service.adapt_strategy(
            src_project,
            dst_project,
            sample_knowledge.id,
        )

        assert adaptation.expected_outcomes_json is not None
        assert "expected_metrics" in adaptation.expected_outcomes_json

    def test_adaptation_has_uncertainty_notes(self, db_session, sample_projects, sample_knowledge):
        """Test that adaptation includes uncertainty notes."""
        src_project, dst_project = sample_projects
        service = StrategyAdaptationService(db_session)

        adaptation = service.adapt_strategy(
            src_project,
            dst_project,
            sample_knowledge.id,
        )

        assert adaptation.uncertainty_notes_json is not None

    def test_approve_adaptation(self, db_session, sample_projects, sample_knowledge):
        """Test approving an adaptation."""
        src_project, dst_project = sample_projects
        service = StrategyAdaptationService(db_session)

        adaptation = service.adapt_strategy(
            src_project,
            dst_project,
            sample_knowledge.id,
        )

        approved = service.approve_adaptation(
            adaptation.id, dst_project.id, "test-user"
        )

        assert approved.status == "approved"

    def test_create_experiment_for_adaptation(self, db_session, sample_projects, sample_knowledge):
        """Test creating experiment for approved adaptation."""
        src_project, dst_project = sample_projects
        service = StrategyAdaptationService(db_session)

        adaptation = service.adapt_strategy(
            src_project,
            dst_project,
            sample_knowledge.id,
        )

        # Approve first
        service.approve_adaptation(adaptation.id, dst_project.id, "test-user")

        # Create experiment
        experiment = service.create_experiment_for_adaptation(
            adaptation.id, dst_project.id
        )

        assert experiment is not None
        assert experiment.id is not None


class TestTransferLearning:
    """Tests for transfer learning service."""

    def test_record_transfer_outcome(self, db_session, sample_projects, sample_knowledge):
        """Test recording a transfer outcome."""
        src_project, dst_project = sample_projects
        adaptation_service = StrategyAdaptationService(db_session)
        learning_service = TransferLearningService(db_session)

        # Create and approve adaptation
        adaptation = adaptation_service.adapt_strategy(
            src_project,
            dst_project,
            sample_knowledge.id,
        )
        adaptation_service.approve_adaptation(adaptation.id, dst_project.id, "test-user")

        # Record outcome
        outcome = learning_service.record_transfer_outcome(
            adaptation.id,
            dst_project.id,
            actual_suitability=0.75,
            actual_outcome={
                "success": True,
                "metrics": {"conversion_rate": 0.05},
            },
        )

        assert outcome.id is not None
        assert outcome.adaptation_id == adaptation.id
        assert outcome.project_id == dst_project.id
        assert outcome.actual_suitability == 0.75
        assert outcome.evaluation_score >= 0.0
        assert outcome.confidence >= 0.0
        assert outcome.status == "completed"

    def test_transfer_outcome_has_evaluation(self, db_session, sample_projects, sample_knowledge):
        """Test that transfer outcome includes evaluation."""
        src_project, dst_project = sample_projects
        adaptation_service = StrategyAdaptationService(db_session)
        learning_service = TransferLearningService(db_session)

        adaptation = adaptation_service.adapt_strategy(
            src_project,
            dst_project,
            sample_knowledge.id,
        )
        adaptation_service.approve_adaptation(adaptation.id, dst_project.id, "test-user")

        outcome = learning_service.record_transfer_outcome(
            adaptation.id,
            dst_project.id,
            actual_suitability=0.75,
            actual_outcome={"success": True},
        )

        assert outcome.evaluation_score is not None
        assert outcome.success_factors_json is not None
        assert outcome.failure_factors_json is not None
        assert outcome.context_differences_json is not None

    def test_transfer_learnings_created(self, db_session, sample_projects, sample_knowledge):
        """Test that learnings are created from outcomes."""
        src_project, dst_project = sample_projects
        adaptation_service = StrategyAdaptationService(db_session)
        learning_service = TransferLearningService(db_session)

        adaptation = adaptation_service.adapt_strategy(
            src_project,
            dst_project,
            sample_knowledge.id,
        )
        adaptation_service.approve_adaptation(adaptation.id, dst_project.id, "test-user")

        learning_service.record_transfer_outcome(
            adaptation.id,
            dst_project.id,
            actual_suitability=0.75,
            actual_outcome={"success": True},
        )

        learnings = learning_service.get_transfer_learnings(dst_project.id)
        assert len(learnings) > 0

    def test_transfer_statistics(self, db_session, sample_projects, sample_knowledge):
        """Test transfer statistics calculation."""
        src_project, dst_project = sample_projects
        adaptation_service = StrategyAdaptationService(db_session)
        learning_service = TransferLearningService(db_session)

        adaptation = adaptation_service.adapt_strategy(
            src_project,
            dst_project,
            sample_knowledge.id,
        )
        adaptation_service.approve_adaptation(adaptation.id, dst_project.id, "test-user")

        learning_service.record_transfer_outcome(
            adaptation.id,
            dst_project.id,
            actual_suitability=0.75,
            actual_outcome={"success": True},
        )

        stats = learning_service.get_transfer_statistics(dst_project.id)

        assert stats["total_transfers"] == 1
        assert stats["avg_evaluation_score"] >= 0.0
        assert stats["success_rate"] >= 0.0
        assert stats["learning_count"] > 0

    def test_improve_transfer_recommendations(self, db_session, sample_projects, sample_knowledge):
        """Test improving transfer recommendations."""
        src_project, dst_project = sample_projects
        adaptation_service = StrategyAdaptationService(db_session)
        learning_service = TransferLearningService(db_session)

        adaptation = adaptation_service.adapt_strategy(
            src_project,
            dst_project,
            sample_knowledge.id,
        )
        adaptation_service.approve_adaptation(adaptation.id, dst_project.id, "test-user")

        learning_service.record_transfer_outcome(
            adaptation.id,
            dst_project.id,
            actual_suitability=0.75,
            actual_outcome={"success": True},
        )

        result = learning_service.improve_transfer_recommendations(
            dst_project.id, src_project.id, dst_project.id
        )

        assert "adjustments" in result
        assert "applicable_learnings" in result
        assert "recommendation" in result


class TestCrossProductIntegration:
    """Integration tests for cross-product learning."""

    def test_full_transfer_workflow(self, db_session, sample_projects, sample_knowledge):
        """Test complete transfer workflow."""
        src_project, dst_project = sample_projects
        similarity_engine = SemanticSimilarityEngine(db_session)
        adaptation_service = StrategyAdaptationService(db_session)
        learning_service = TransferLearningService(db_session)

        # 1. Compare products
        comparison = similarity_engine.compare_products(src_project, dst_project)
        assert comparison.id is not None

        # 2. Adapt strategy
        adaptation = adaptation_service.adapt_strategy(
            src_project,
            dst_project,
            sample_knowledge.id,
        )
        assert adaptation.id is not None

        # 3. Approve adaptation
        approved = adaptation_service.approve_adaptation(
            adaptation.id, dst_project.id, "test-user"
        )
        assert approved.status == "approved"

        # 4. Create experiment
        experiment = adaptation_service.create_experiment_for_adaptation(
            adaptation.id, dst_project.id
        )
        assert experiment.id is not None

        # 5. Record outcome
        outcome = learning_service.record_transfer_outcome(
            adaptation.id,
            dst_project.id,
            actual_suitability=0.75,
            actual_outcome={"success": True},
        )
        assert outcome.id is not None

        # 6. Get statistics
        stats = learning_service.get_transfer_statistics(dst_project.id)
        assert stats["total_transfers"] == 1

    def test_insufficient_evidence_classification(self, db_session, sample_projects):
        """Test insufficient evidence classification."""
        src_project, dst_project = sample_projects
        service = StrategyAdaptationService(db_session)

        # Create knowledge with low confidence — must be 'validated' and
        # covered by the source share policy to cross the boundary at all
        db_session.add(PortfolioSharePolicy(
            project_id=src_project.id, enabled=True,
            share_kinds=["learning"]))
        knowledge = ReusableKnowledgeItem(
            id="low-conf-knowledge",
            source_project_id=src_project.id,
            kind="learning",
            title="Low confidence strategy",
            pattern="Uncertain pattern",
            context_tags=[],
            status="validated",
            confidence=0.3,
            dedup_key="low-conf-strategy",
            evidence_json={},
            provenance_json={},
        )
        db_session.add(knowledge)
        db_session.commit()

        adaptation = service.adapt_strategy(
            src_project,
            dst_project,
            knowledge.id,
        )

        assert adaptation.transfer_classification in [
            "requires_human_review",
            "insufficient_evidence",
            "incompatible",
        ]

    def test_incompatible_strategy_rejected(self, db_session, sample_projects, sample_knowledge):
        """Test that incompatible strategies are rejected."""
        src_project, dst_project = sample_projects
        # Make products very different
        src_project.category = "saas"
        dst_project.category = "hardware"
        db_session.commit()

        service = StrategyAdaptationService(db_session)
        adaptation = service.adapt_strategy(
            src_project,
            dst_project,
            sample_knowledge.id,
        )

        # Should be classified as incompatible or require review
        assert adaptation.transfer_classification in [
            "incompatible",
            "requires_human_review",
            "insufficient_evidence",
        ]

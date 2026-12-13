"""Tests for Stage 21: Autonomous AI Sales Agent."""

from __future__ import annotations

import asyncio
import pytest
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from unittest.mock import Mock, patch, AsyncMock
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.models import (
    Base,
    Project,
    Prospect,
    CrmContact,
    CrmOrganization,
    CrmInteraction,
    CrmConversion,
    CrmFollowup,
    TargetProfile,
    LeadScore,
    SalesMessage,
    MessageExperiment,
    FollowUpSchedule,
    ConversationIntelligence,
    PipelineStage,
    SalesOutcome,
)
from app.services.lead_scoring import LeadScoringService
from app.services.sales_personalization import SalesPersonalizationService
from app.services.message_experimentation import MessageExperimentService
from app.services.followup_management import FollowUpManagementService
from app.services.conversation_intelligence import ConversationIntelligenceService
from app.services.pipeline_automation import PipelineAutomationService
from app.services.sales_outcome import SalesOutcomeService
from app.core.errors import UnprocessableEntityError as ValidationError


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
def sample_project(db_session):
    """Create a sample project for testing."""
    project = Project(
        id="test-project-1",
        name="Test Sales Project",
        slug="test-sales-project",
        category="sales",
        description="Project for sales agent testing",
    )
    db_session.add(project)
    db_session.commit()
    return project


@pytest.fixture
def sample_prospect(db_session, sample_project):
    """Create a sample prospect for testing."""
    prospect = Prospect(
        id="test-prospect-1",
        project_id=sample_project.id,
        name="Test Prospect",
        prospect_type="organization",
        industry="Technology",
        geography="San Francisco, CA",
        description="A technology company looking for sales automation",
        website="https://testprospect.com",
        qualification_score=Decimal("75.00"),
        qualification_status="qualified",
        verification_status="verified",
        lifecycle_status="qualified",
    )
    db_session.add(prospect)
    db_session.commit()
    return prospect


@pytest.fixture
def sample_contact(db_session, sample_project, sample_prospect):
    """Create a sample contact for testing."""
    org = CrmOrganization(
        id="test-org-1",
        project_id=sample_project.id,
        prospect_id=sample_prospect.id,
        name="Test Organization",
        website="https://testorg.com",
        industry="Technology",
    )
    db_session.add(org)
    db_session.commit()

    contact = CrmContact(
        id="test-contact-1",
        project_id=sample_project.id,
        organization_id=org.id,
        prospect_id=sample_prospect.id,
        name="John Doe",
        role="CTO",
        email="john@testorg.com",
        verification_status="verified",
    )
    db_session.add(contact)
    db_session.commit()
    return contact


@pytest.fixture
def sample_target_profile(db_session, sample_project):
    """Create a sample target profile for testing."""
    profile = TargetProfile(
        id="test-profile-1",
        project_id=sample_project.id,
        name="Tech Companies",
        target_type="organization",
        industries=["Technology", "Software", "SaaS"],
        target_audience="CTOs and VPs of Sales",
        org_sizes=["50-200", "200-1000"],
        geography="United States",
        locations=["San Francisco", "New York", "Austin"],
        business_needs="sales automation, lead generation, CRM integration",
        desired_characteristics=["growth-oriented", "tech-savvy"],
    )
    db_session.add(profile)
    db_session.commit()
    return profile


class TestLeadScoringService:
    """Tests for lead scoring service."""

    def test_score_lead_basic(self, db_session, sample_project, sample_prospect, sample_target_profile):
        """Test basic lead scoring."""
        # Link prospect to profile
        sample_prospect.target_profile_id = sample_target_profile.id
        db_session.commit()

        service = LeadScoringService(db_session)
        score = service.score_lead(sample_project.id, sample_prospect.id)

        assert score.id is not None
        assert score.project_id == sample_project.id
        assert score.prospect_id == sample_prospect.id
        assert score.overall_score is not None
        assert float(score.overall_score) >= 0
        assert float(score.overall_score) <= 100
        assert score.confidence in ("high", "medium", "low")
        assert score.score_type == "deterministic"

    def test_score_lead_with_contact(self, db_session, sample_project, sample_prospect, sample_contact):
        """Test lead scoring with contact information."""
        service = LeadScoringService(db_session)
        score = service.score_lead(
            sample_project.id, sample_prospect.id, sample_contact.id
        )

        assert score.contact_id == sample_contact.id
        assert score.overall_score is not None

    def test_score_lead_caching(self, db_session, sample_project, sample_prospect):
        """Test that lead scoring caches results."""
        service = LeadScoringService(db_session)

        # Score twice
        score1 = service.score_lead(sample_project.id, sample_prospect.id)
        score2 = service.score_lead(sample_project.id, sample_prospect.id)

        # Should return same score (cached)
        assert score1.id == score2.id

    def test_score_lead_force_rescore(self, db_session, sample_project, sample_prospect):
        """Test force rescore."""
        service = LeadScoringService(db_session)

        score1 = service.score_lead(sample_project.id, sample_prospect.id)
        score2 = service.score_lead(
            sample_project.id, sample_prospect.id, force_rescore=True
        )

        # Should create new score
        assert score1.id != score2.id

    def test_list_lead_scores(self, db_session, sample_project, sample_prospect):
        """Test listing lead scores."""
        service = LeadScoringService(db_session)

        # Create multiple scores
        service.score_lead(sample_project.id, sample_prospect.id)

        scores, total = service.list_lead_scores(sample_project.id)
        assert total >= 1
        assert len(scores) >= 1

    def test_batch_score_leads(self, db_session, sample_project, sample_prospect):
        """Test batch scoring."""
        service = LeadScoringService(db_session)

        result = service.batch_score_leads(sample_project.id, [sample_prospect.id])

        assert result["total"] == 1
        assert result["scored"] == 1
        assert result["errors"] == 0


class TestSalesPersonalizationService:
    """Tests for sales personalization service."""

    def test_generate_message_template(self, db_session, sample_project, sample_prospect, sample_contact):
        """Test message generation with template fallback."""
        service = SalesPersonalizationService(db_session)

        message = asyncio.run(service.generate_personalized_message(
            sample_project.id,
            sample_prospect.id,
            "initial_outreach",
            sample_contact.id,
            use_llm=False,  # Use template for testing
        ))

        assert message.id is not None
        assert message.project_id == sample_project.id
        assert message.prospect_id == sample_prospect.id
        assert message.message_type == "initial_outreach"
        assert message.body is not None
        assert len(message.body) > 0
        assert message.verification_status in ("verified", "needs_review", "failed")

    def test_generate_message_with_llm(self, db_session, sample_project, sample_prospect, sample_contact):
        """Test message generation with LLM (mocked)."""
        service = SalesPersonalizationService(db_session)

        # Mock LLM provider
        with patch('app.intelligence.providers.get_provider') as mock_provider:
            mock_provider.return_value.complete = AsyncMock(
                return_value=Mock(text='{"subject": "Test Subject", "body": "Test body content"}')
            )

            message = asyncio.run(service.generate_personalized_message(
                sample_project.id,
                sample_prospect.id,
                "initial_outreach",
                sample_contact.id,
                use_llm=True,
            ))

            assert message.id is not None
            assert message.body is not None

    def test_verify_message(self, db_session):
        """Test message verification."""
        service = SalesPersonalizationService(db_session)

        # Test clean message
        clean_message = {
            "subject": "Test Subject",
            "body": "This is a clean test message without any issues. It provides valuable information about our product and services.",
        }
        context = {"factors_used": ["name", "industry"]}

        result = service._verify_message(clean_message, context)
        assert result["status"] == "verified"
        assert len(result["issues"]) == 0

        # Test message with issues
        problematic_message = {
            "subject": "Test",
            "body": "This message has password123 and guaranteed results! It is very long and contains sensitive information that should not be shared.",
        }

        result = service._verify_message(problematic_message, context)
        assert result["status"] in ("needs_review", "failed")
        assert len(result["issues"]) > 0

    def test_approve_message(self, db_session, sample_project, sample_prospect):
        """Test message approval."""
        service = SalesPersonalizationService(db_session)

        # Create a verified message
        message = SalesMessage(
            project_id=sample_project.id,
            prospect_id=sample_prospect.id,
            message_type="initial_outreach",
            body="Test message body",
            verification_status="verified",
            status="draft",
        )
        db_session.add(message)
        db_session.commit()

        # Approve message
        approved = service.approve_message(sample_project.id, message.id)
        assert approved.status == "approved"

    def test_list_messages(self, db_session, sample_project, sample_prospect):
        """Test listing messages."""
        service = SalesPersonalizationService(db_session)

        # Create messages
        for i in range(3):
            message = SalesMessage(
                project_id=sample_project.id,
                prospect_id=sample_prospect.id,
                message_type="initial_outreach",
                body=f"Test message {i}",
                verification_status="verified",
                status="draft",
            )
            db_session.add(message)
        db_session.commit()

        messages, total = service.list_messages(sample_project.id)
        assert total == 3
        assert len(messages) == 3


class TestMessageExperimentationService:
    """Tests for message experimentation service."""

    def test_create_experiment(self, db_session, sample_project):
        """Test creating a message experiment."""
        service = MessageExperimentService(db_session)

        variants = [
            {"id": "variant_a", "content": {"subject": "Subject A", "body": "Body A"}},
            {"id": "variant_b", "content": {"subject": "Subject B", "body": "Body B"}},
        ]

        experiment = service.create_experiment(
            sample_project.id,
            "Test Experiment",
            "initial_outreach",
            variants,
            "Test description",
        )

        assert experiment.id is not None
        assert experiment.name == "Test Experiment"
        assert experiment.status == "draft"
        assert len(experiment.variants_json) == 2

    def test_start_experiment(self, db_session, sample_project):
        """Test starting an experiment."""
        service = MessageExperimentService(db_session)

        variants = [
            {"id": "variant_a", "content": {"subject": "Subject A", "body": "Body A"}},
            {"id": "variant_b", "content": {"subject": "Subject B", "body": "Body B"}},
        ]

        experiment = service.create_experiment(
            sample_project.id, "Test", "initial_outreach", variants
        )

        started = service.start_experiment(sample_project.id, experiment.id)
        assert started.status == "active"
        assert started.started_at is not None

    def test_assign_variant(self, db_session, sample_project, sample_prospect):
        """Test variant assignment."""
        service = MessageExperimentService(db_session)

        variants = [
            {"id": "variant_a", "content": {"subject": "Subject A", "body": "Body A"}},
            {"id": "variant_b", "content": {"subject": "Subject B", "body": "Body B"}},
        ]

        experiment = service.create_experiment(
            sample_project.id, "Test", "initial_outreach", variants
        )
        service.start_experiment(sample_project.id, experiment.id)

        assignment = service.assign_variant(
            sample_project.id, experiment.id, sample_prospect.id
        )

        assert assignment["variant_id"] in ["variant_a", "variant_b"]
        assert assignment["already_assigned"] is False

    def test_record_message_events(self, db_session, sample_project, sample_prospect):
        """Test recording message events."""
        service = MessageExperimentService(db_session)

        variants = [
            {"id": "variant_a", "content": {"subject": "Subject A", "body": "Body A"}},
            {"id": "variant_b", "content": {"subject": "Subject B", "body": "Body B"}},
        ]

        experiment = service.create_experiment(
            sample_project.id, "Test", "initial_outreach", variants
        )
        service.start_experiment(sample_project.id, experiment.id)

        # Record events
        service.record_message_sent(
            sample_project.id, experiment.id, "variant_a", sample_prospect.id, "msg-1"
        )
        service.record_message_reply(
            sample_project.id, experiment.id, "variant_a", sample_prospect.id, "msg-1"
        )
        service.record_message_conversion(
            sample_project.id, experiment.id, "variant_a", sample_prospect.id, "msg-1"
        )

        # Check results
        results = service.get_experiment_results(sample_project.id, experiment.id)
        assert results["total_sent"] == 1
        assert results["total_replies"] == 1
        assert results["total_conversions"] == 1

    def test_complete_experiment(self, db_session, sample_project, sample_prospect):
        """Test completing an experiment."""
        service = MessageExperimentService(db_session)

        variants = [
            {"id": "variant_a", "content": {"subject": "Subject A", "body": "Body A"}},
            {"id": "variant_b", "content": {"subject": "Subject B", "body": "Body B"}},
        ]

        experiment = service.create_experiment(
            sample_project.id, "Test", "initial_outreach", variants
        )
        service.start_experiment(sample_project.id, experiment.id)

        # Record some events
        for i in range(10):
            variant = "variant_a" if i % 2 == 0 else "variant_b"
            service.record_message_sent(
                sample_project.id, experiment.id, variant, sample_prospect.id, f"msg-{i}"
            )
            if i % 3 == 0:
                service.record_message_reply(
                    sample_project.id, experiment.id, variant, sample_prospect.id, f"msg-{i}"
                )

        # Complete experiment
        completed = service.complete_experiment(sample_project.id, experiment.id)
        assert completed.status == "completed"
        assert completed.completed_at is not None
        assert completed.variant_results is not None


class TestFollowUpManagementService:
    """Tests for follow-up management service."""

    def test_schedule_followup(self, db_session, sample_project, sample_prospect):
        """Test scheduling a follow-up."""
        service = FollowUpManagementService(db_session)

        scheduled_at = datetime.now(timezone.utc) + timedelta(days=1)
        followup = service.schedule_followup(
            sample_project.id,
            sample_prospect.id,
            "nurture",
            scheduled_at,
        )

        assert followup.id is not None
        assert followup.status == "scheduled"
        assert followup.followup_type == "nurture"

    def test_schedule_followup_duplicate(self, db_session, sample_project, sample_prospect):
        """Test that duplicate follow-ups are prevented."""
        service = FollowUpManagementService(db_session)

        scheduled_at = datetime.now(timezone.utc) + timedelta(days=1)

        # Schedule first follow-up
        service.schedule_followup(
            sample_project.id, sample_prospect.id, "nurture", scheduled_at
        )

        # Try to schedule second follow-up
        with pytest.raises(ValidationError):
            service.schedule_followup(
                sample_project.id, sample_prospect.id, "nurture", scheduled_at
            )

    def test_process_due_followups(self, db_session, sample_project, sample_prospect):
        """Test processing due follow-ups."""
        service = FollowUpManagementService(db_session)

        # Schedule a follow-up in the past
        scheduled_at = datetime.now(timezone.utc) - timedelta(hours=1)
        service.schedule_followup(
            sample_project.id, sample_prospect.id, "nurture", scheduled_at
        )

        # Process follow-ups
        result = service.process_due_followups(sample_project.id)

        assert result["processed"] == 1
        assert result["sent"] == 1

    def test_stop_conditions_unsubscribe(self, db_session, sample_project, sample_prospect, sample_contact):
        """Test that unsubscribe stops follow-ups."""
        service = FollowUpManagementService(db_session)

        # Mark contact as unsubscribed
        sample_contact.metadata_json = {"unsubscribed": True}
        db_session.commit()

        # Try to schedule follow-up
        scheduled_at = datetime.now(timezone.utc) + timedelta(days=1)

        with pytest.raises(ValidationError) as exc_info:
            service.schedule_followup(
                sample_project.id, sample_prospect.id, "nurture", scheduled_at, sample_contact.id
            )

        assert "unsubscribed" in str(exc_info.value)

    def test_stop_conditions_conversion(self, db_session, sample_project, sample_prospect):
        """Test that conversion stops follow-ups."""
        service = FollowUpManagementService(db_session)

        # Create conversion
        conversion = CrmConversion(
            project_id=sample_project.id,
            prospect_id=sample_prospect.id,
            outcome="converted",
            occurred_at=datetime.now(timezone.utc),
        )
        db_session.add(conversion)
        db_session.commit()

        # Try to schedule follow-up
        scheduled_at = datetime.now(timezone.utc) + timedelta(days=1)

        with pytest.raises(ValidationError) as exc_info:
            service.schedule_followup(
                sample_project.id, sample_prospect.id, "nurture", scheduled_at
            )

        assert "converted" in str(exc_info.value)

    def test_cancel_followup(self, db_session, sample_project, sample_prospect):
        """Test cancelling a follow-up."""
        service = FollowUpManagementService(db_session)

        scheduled_at = datetime.now(timezone.utc) + timedelta(days=1)
        followup = service.schedule_followup(
            sample_project.id, sample_prospect.id, "nurture", scheduled_at
        )

        cancelled = service.cancel_followup(
            sample_project.id, followup.id, "Test cancellation"
        )

        assert cancelled.status == "cancelled"
        assert cancelled.stop_reason == "Test cancellation"

    def test_get_followup_stats(self, db_session, sample_project, sample_prospect):
        """Test follow-up statistics."""
        service = FollowUpManagementService(db_session)

        # Schedule multiple follow-ups
        for i in range(3):
            scheduled_at = datetime.now(timezone.utc) + timedelta(days=i+1)
            try:
                service.schedule_followup(
                    sample_project.id, sample_prospect.id, "nurture", scheduled_at
                )
            except ValidationError:
                pass  # Expected for duplicates

        stats = service.get_followup_stats(sample_project.id)
        assert stats["total"] >= 1


class TestConversationIntelligenceService:
    """Tests for conversation intelligence service."""

    def test_classify_positive_interest(self, db_session, sample_project, sample_prospect):
        """Test classifying positive interest."""
        service = ConversationIntelligenceService(db_session)

        conversation = service.classify_response(
            sample_project.id,
            sample_prospect.id,
            "I'm very interested in learning more about your product. This sounds great!",
        )

        assert conversation.response_type == "positive_interest"
        assert float(conversation.confidence) > 0.5
        assert conversation.requires_human_review is False

    def test_classify_unsubscribe(self, db_session, sample_project, sample_prospect):
        """Test classifying unsubscribe."""
        service = ConversationIntelligenceService(db_session)

        conversation = service.classify_response(
            sample_project.id,
            sample_prospect.id,
            "Please unsubscribe me from your emails.",
        )

        assert conversation.response_type == "unsubscribe"
        assert conversation.requires_human_review is True

    def test_classify_meeting_request(self, db_session, sample_project, sample_prospect):
        """Test classifying meeting request."""
        service = ConversationIntelligenceService(db_session)

        conversation = service.classify_response(
            sample_project.id,
            sample_prospect.id,
            "I'd like to schedule a meeting to discuss this further.",
        )

        assert conversation.response_type == "meeting_request"
        assert conversation.requires_human_review is False

    def test_classify_pricing_inquiry(self, db_session, sample_project, sample_prospect):
        """Test classifying pricing inquiry."""
        service = ConversationIntelligenceService(db_session)

        conversation = service.classify_response(
            sample_project.id,
            sample_prospect.id,
            "What is the pricing for your product?",
        )

        assert conversation.response_type == "pricing_inquiry"
        assert conversation.requires_human_review is False

    def test_classify_uncertain(self, db_session, sample_project, sample_prospect):
        """Test classifying uncertain response."""
        service = ConversationIntelligenceService(db_session)

        conversation = service.classify_response(
            sample_project.id,
            sample_prospect.id,
            "asdfghjkl",
        )

        assert conversation.response_type == "uncertain"
        assert conversation.requires_human_review is True

    def test_classify_with_actions(self, db_session, sample_project, sample_prospect):
        """Test that classification takes appropriate actions."""
        service = ConversationIntelligenceService(db_session)

        conversation = service.classify_response(
            sample_project.id,
            sample_prospect.id,
            "I'm very interested! This sounds perfect for our needs.",
        )

        assert conversation.response_type == "positive_interest"
        assert conversation.actions_taken is not None
        assert len(conversation.actions_taken) > 0
        assert conversation.followup_created is True

    def test_list_conversations(self, db_session, sample_project, sample_prospect):
        """Test listing conversations."""
        service = ConversationIntelligenceService(db_session)

        # Create multiple conversations
        for i in range(3):
            service.classify_response(
                sample_project.id,
                sample_prospect.id,
                f"Test message {i}",
            )

        conversations, total = service.list_conversations(sample_project.id)
        assert total == 3
        assert len(conversations) == 3

    def test_get_conversation_stats(self, db_session, sample_project, sample_prospect):
        """Test conversation statistics."""
        service = ConversationIntelligenceService(db_session)

        # Create conversations of different types
        service.classify_response(sample_project.id, sample_prospect.id, "I'm interested")
        service.classify_response(sample_project.id, sample_prospect.id, "Please unsubscribe")
        service.classify_response(sample_project.id, sample_prospect.id, "asdfghjkl")

        stats = service.get_conversation_stats(sample_project.id)
        assert stats["total"] == 3
        assert "positive_interest" in stats["by_type"]
        assert "unsubscribe" in stats["by_type"]
        assert "uncertain" in stats["by_type"]


class TestPipelineAutomationService:
    """Tests for pipeline automation service."""

    def test_update_pipeline_stage(self, db_session, sample_project, sample_prospect):
        """Test updating pipeline stage."""
        service = PipelineAutomationService(db_session)

        stage = service.update_pipeline_stage(
            sample_project.id, sample_prospect.id, "engaged"
        )

        assert stage.id is not None
        assert stage.current_stage == "engaged"
        assert stage.confidence is not None
        assert stage.next_best_action is not None

    def test_sync_with_crm_lifecycle(self, db_session, sample_project, sample_prospect):
        """Test syncing pipeline stage with CRM lifecycle."""
        service = PipelineAutomationService(db_session)

        # Set CRM lifecycle
        sample_prospect.lifecycle_status = "qualified"
        db_session.commit()

        stage = service.sync_with_crm_lifecycle(sample_project.id, sample_prospect.id)
        assert stage.current_stage == "contacted"  # qualified maps to contacted

    def test_detect_stalled_lead(self, db_session, sample_project, sample_prospect):
        """Test stalled lead detection."""
        service = PipelineAutomationService(db_session)

        # Create stage with old timestamp via update_pipeline_stage
        stage = service.update_pipeline_stage(
            sample_project.id, sample_prospect.id, "engaged"
        )

        # Manually set old timestamp to simulate stalled lead
        stage.stage_entered_at = datetime.now(timezone.utc) - timedelta(days=20)
        stage.stalled_reason = "No activity for 20 days in engaged stage"
        db_session.commit()

        stalled = service.get_stalled_leads(sample_project.id, days_threshold=14)
        assert len(stalled) >= 1

    def test_get_pipeline_summary(self, db_session, sample_project, sample_prospect):
        """Test pipeline summary."""
        service = PipelineAutomationService(db_session)

        # Create stages for different prospects
        for i in range(3):
            prospect = Prospect(
                id=f"prospect-{i}",
                project_id=sample_project.id,
                name=f"Prospect {i}",
                lifecycle_status="qualified",
            )
            db_session.add(prospect)
            db_session.commit()

            service.update_pipeline_stage(
                sample_project.id, prospect.id, "engaged"
            )

        summary = service.get_pipeline_summary(sample_project.id)
        assert summary["total_prospects"] >= 3
        assert "engaged" in summary["by_stage"]


class TestSalesOutcomeService:
    """Tests for sales outcome service."""

    def test_record_outcome(self, db_session, sample_project, sample_prospect):
        """Test recording a sales outcome."""
        service = SalesOutcomeService(db_session)

        outcome = service.record_outcome(
            sample_project.id,
            sample_prospect.id,
            "conversion",
            outcome_value=10000.0,
            outcome_details={"deal_size": 10000, "close_date": "2024-01-01"},
        )

        assert outcome.id is not None
        assert outcome.outcome_type == "conversion"
        assert outcome.outcome_value == Decimal("10000.0")
        assert outcome.learning_record_id is not None  # Should create learning record

    def test_record_lost_outcome(self, db_session, sample_project, sample_prospect):
        """Test recording a lost outcome."""
        service = SalesOutcomeService(db_session)

        outcome = service.record_outcome(
            sample_project.id,
            sample_prospect.id,
            "lost",
            outcome_details={"reason": "price_too_high"},
        )

        assert outcome.outcome_type == "lost"
        assert outcome.learning_record_id is not None

    def test_list_outcomes(self, db_session, sample_project, sample_prospect):
        """Test listing outcomes."""
        service = SalesOutcomeService(db_session)

        # Record multiple outcomes
        for i in range(3):
            service.record_outcome(
                sample_project.id,
                sample_prospect.id,
                "meeting_booked" if i % 2 == 0 else "conversion",
                outcome_value=5000.0 if i % 2 == 0 else 10000.0,
            )

        outcomes, total = service.list_outcomes(sample_project.id)
        assert total == 3
        assert len(outcomes) == 3

    def test_get_outcome_stats(self, db_session, sample_project, sample_prospect):
        """Test outcome statistics."""
        service = SalesOutcomeService(db_session)

        # Record outcomes
        service.record_outcome(
            sample_project.id, sample_prospect.id, "conversion", outcome_value=10000.0
        )
        service.record_outcome(
            sample_project.id, sample_prospect.id, "meeting_booked", outcome_value=0
        )

        stats = service.get_outcome_stats(sample_project.id)
        assert stats["total"] == 2
        assert stats["total_value"] == 10000.0
        assert "conversion" in stats["by_type"]
        assert "meeting_booked" in stats["by_type"]

    def test_get_learning_insights(self, db_session, sample_project, sample_prospect):
        """Test learning insights."""
        service = SalesOutcomeService(db_session)

        # Record outcome (should create learning record)
        service.record_outcome(
            sample_project.id, sample_prospect.id, "conversion", outcome_value=10000.0
        )

        insights = service.get_learning_insights(sample_project.id)
        assert len(insights) >= 1
        assert insights[0]["title"] is not None

    def test_analyze_outcome_patterns(self, db_session, sample_project, sample_prospect):
        """Test outcome pattern analysis."""
        service = SalesOutcomeService(db_session)

        # Record outcomes
        service.record_outcome(
            sample_project.id, sample_prospect.id, "conversion", outcome_value=10000.0
        )
        service.record_outcome(
            sample_project.id, sample_prospect.id, "meeting_booked", outcome_value=0
        )

        patterns = service.analyze_outcome_patterns(sample_project.id, days=30)
        assert patterns["total_outcomes"] == 2
        assert "type_analysis" in patterns


class TestIntegration:
    """Integration tests for the complete sales agent workflow."""

    def test_full_sales_workflow(self, db_session, sample_project, sample_prospect, sample_contact, sample_target_profile):
        """Test complete sales workflow from scoring to outcome."""
        # Link prospect to profile
        sample_prospect.target_profile_id = sample_target_profile.id
        db_session.commit()

        # 1. Score the lead
        scoring_service = LeadScoringService(db_session)
        score = scoring_service.score_lead(sample_project.id, sample_prospect.id)
        assert score.overall_score is not None

        # 2. Generate personalized message
        personalization_service = SalesPersonalizationService(db_session)
        message = asyncio.run(personalization_service.generate_personalized_message(
            sample_project.id,
            sample_prospect.id,
            "initial_outreach",
            sample_contact.id,
            use_llm=False,
        ))
        assert message.verification_status in ("verified", "needs_review")

        # 3. Approve message
        if message.verification_status == "verified":
            approved_message = personalization_service.approve_message(
                sample_project.id, message.id
            )
            assert approved_message.status == "approved"

        # 4. Schedule follow-up
        followup_service = FollowUpManagementService(db_session)
        scheduled_at = datetime.now(timezone.utc) + timedelta(days=1)
        followup = followup_service.schedule_followup(
            sample_project.id, sample_prospect.id, "nurture", scheduled_at
        )
        assert followup.status == "scheduled"

        # 5. Classify a response
        conversation_service = ConversationIntelligenceService(db_session)
        conversation = conversation_service.classify_response(
            sample_project.id,
            sample_prospect.id,
            "I'm very interested in your product! This sounds great for our needs.",
            sample_contact.id,
        )
        assert conversation.response_type == "positive_interest"

        # 6. Update pipeline stage
        pipeline_service = PipelineAutomationService(db_session)
        stage = pipeline_service.update_pipeline_stage(
            sample_project.id, sample_prospect.id, "engaged"
        )
        assert stage.current_stage == "engaged"

        # 7. Record outcome
        outcome_service = SalesOutcomeService(db_session)
        outcome = outcome_service.record_outcome(
            sample_project.id,
            sample_prospect.id,
            "meeting_booked",
            outcome_details={"meeting_date": "2024-01-15"},
        )
        assert outcome.outcome_type == "meeting_booked"

        # 8. Verify learning record was created
        assert outcome.learning_record_id is not None

    def test_unsubscribe_stops_workflow(self, db_session, sample_project, sample_prospect, sample_contact):
        """Test that unsubscribe stops the sales workflow."""
        # Mark contact as unsubscribed
        sample_contact.metadata_json = {"unsubscribed": True}
        db_session.commit()

        # Try to schedule follow-up
        followup_service = FollowUpManagementService(db_session)
        scheduled_at = datetime.now(timezone.utc) + timedelta(days=1)

        with pytest.raises(ValidationError):
            followup_service.schedule_followup(
                sample_project.id, sample_prospect.id, "nurture", scheduled_at, sample_contact.id
            )

    def test_experiment_integration(self, db_session, sample_project, sample_prospect):
        """Test message experimentation integration."""
        service = MessageExperimentService(db_session)

        # Create experiment
        variants = [
            {"id": "variant_a", "content": {"subject": "Subject A", "body": "Body A"}},
            {"id": "variant_b", "content": {"subject": "Subject B", "body": "Body B"}},
        ]

        experiment = service.create_experiment(
            sample_project.id, "Test Experiment", "initial_outreach", variants
        )
        service.start_experiment(sample_project.id, experiment.id)

        # Assign variant
        assignment = service.assign_variant(
            sample_project.id, experiment.id, sample_prospect.id
        )
        assert assignment["variant_id"] in ["variant_a", "variant_b"]

        # Record events
        service.record_message_sent(
            sample_project.id, experiment.id, assignment["variant_id"], sample_prospect.id, "msg-1"
        )
        service.record_message_reply(
            sample_project.id, experiment.id, assignment["variant_id"], sample_prospect.id, "msg-1"
        )

        # Check results
        results = service.get_experiment_results(sample_project.id, experiment.id)
        assert results["total_sent"] == 1
        assert results["total_replies"] == 1

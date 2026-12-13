"""Stage 21: Autonomous AI Sales Agent

Revision ID: l6m7n8o9p0q1
Revises: k5l6m7n8o9p0
Create Date: 2024-01-21

"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'l6m7n8o9p0q1'
down_revision = 'k5l6m7n8o9p0'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Lead scores
    op.create_table(
        'lead_scores',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('prospect_id', sa.String(36),
                  sa.ForeignKey('prospects.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('contact_id', sa.String(36),
                  sa.ForeignKey('crm_contacts.id', ondelete='SET NULL'),
                  nullable=True, index=True),
        sa.Column('industry_fit_score', sa.Numeric(5, 2), nullable=True),
        sa.Column('geographic_fit_score', sa.Numeric(5, 2), nullable=True),
        sa.Column('org_characteristics_score', sa.Numeric(5, 2), nullable=True),
        sa.Column('customer_requirements_score', sa.Numeric(5, 2), nullable=True),
        sa.Column('engagement_history_score', sa.Numeric(5, 2), nullable=True),
        sa.Column('interaction_recency_score', sa.Numeric(5, 2), nullable=True),
        sa.Column('response_behavior_score', sa.Numeric(5, 2), nullable=True),
        sa.Column('evidence_quality_score', sa.Numeric(5, 2), nullable=True),
        sa.Column('historical_conversion_score', sa.Numeric(5, 2), nullable=True),
        sa.Column('overall_score', sa.Numeric(5, 2), nullable=False),
        sa.Column('conversion_probability', sa.Numeric(5, 4), nullable=True),
        sa.Column('confidence', sa.String(20), nullable=False,
                  server_default='medium'),
        sa.Column('score_type', sa.String(30), nullable=False,
                  server_default='deterministic'),
        sa.Column('score_breakdown', sa.JSON, nullable=True),
        sa.Column('missing_information', sa.JSON, nullable=True),
        sa.Column('recommended_action', sa.Text, nullable=True),
        sa.Column('scored_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint(
            "confidence IN ('high','medium','low')",
            name='ck_lead_score_confidence'),
        sa.CheckConstraint(
            "score_type IN ('deterministic','statistical','hybrid')",
            name='ck_lead_score_type'),
    )
    op.create_index('ix_lead_scores_project_prospect', 'lead_scores',
                    ['project_id', 'prospect_id'])
    op.create_index('ix_lead_scores_project_score', 'lead_scores',
                    ['project_id', 'overall_score'])

    # Sales messages
    op.create_table(
        'sales_messages',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('prospect_id', sa.String(36),
                  sa.ForeignKey('prospects.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('contact_id', sa.String(36),
                  sa.ForeignKey('crm_contacts.id', ondelete='SET NULL'),
                  nullable=True, index=True),
        sa.Column('campaign_id', sa.String(36),
                  sa.ForeignKey('campaigns.id', ondelete='SET NULL'),
                  nullable=True, index=True),
        sa.Column('experiment_id', sa.String(36),
                  sa.ForeignKey('experiments.id', ondelete='SET NULL'),
                  nullable=True, index=True),
        sa.Column('message_type', sa.String(30), nullable=False),
        sa.Column('subject', sa.String(500), nullable=True),
        sa.Column('body', sa.Text, nullable=False),
        sa.Column('personalization_factors', sa.JSON, nullable=True),
        sa.Column('verification_status', sa.String(30), nullable=False,
                  server_default='pending'),
        sa.Column('verification_issues', sa.JSON, nullable=True),
        sa.Column('accuracy_score', sa.Numeric(5, 2), nullable=True),
        sa.Column('relevance_score', sa.Numeric(5, 2), nullable=True),
        sa.Column('variant_id', sa.String(50), nullable=True),
        sa.Column('experiment_group', sa.String(50), nullable=True),
        sa.Column('status', sa.String(30), nullable=False,
                  server_default='draft'),
        sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('delivered_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('opened_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('clicked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('replied_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('converted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by', sa.String(100), nullable=False,
                  server_default='system'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint(
            "message_type IN ('initial_outreach','followup','response',"
            "'meeting_request','proposal','reengagement','custom')",
            name='ck_sales_message_type'),
        sa.CheckConstraint(
            "verification_status IN ('pending','verified','failed',"
            "'needs_review')",
            name='ck_sales_message_verification'),
        sa.CheckConstraint(
            "status IN ('draft','pending_review','approved','sent',"
            "'delivered','opened','clicked','replied','converted',"
            "'bounced','failed','cancelled')",
            name='ck_sales_message_status'),
    )
    op.create_index('ix_sales_messages_project_prospect', 'sales_messages',
                    ['project_id', 'prospect_id'])
    op.create_index('ix_sales_messages_project_experiment', 'sales_messages',
                    ['project_id', 'experiment_id'])

    # Message experiments
    op.create_table(
        'message_experiments',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('name', sa.String(300), nullable=False),
        sa.Column('description', sa.Text, nullable=True),
        sa.Column('message_type', sa.String(30), nullable=False),
        sa.Column('variants_json', sa.JSON, nullable=False),
        sa.Column('audience_filter', sa.JSON, nullable=True),
        sa.Column('status', sa.String(30), nullable=False,
                  server_default='draft'),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('total_sent', sa.Integer, nullable=False, server_default='0'),
        sa.Column('total_replies', sa.Integer, nullable=False, server_default='0'),
        sa.Column('total_conversions', sa.Integer, nullable=False, server_default='0'),
        sa.Column('variant_results', sa.JSON, nullable=True),
        sa.Column('statistical_significance', sa.Numeric(5, 4), nullable=True),
        sa.Column('winning_variant', sa.String(50), nullable=True),
        sa.Column('created_by', sa.String(100), nullable=False,
                  server_default='system'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('draft','active','paused','completed','cancelled')",
            name='ck_message_experiment_status'),
    )
    op.create_index('ix_message_experiments_project_status',
                    'message_experiments', ['project_id', 'status'])

    # Follow-up schedules
    op.create_table(
        'followup_schedules',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('prospect_id', sa.String(36),
                  sa.ForeignKey('prospects.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('contact_id', sa.String(36),
                  sa.ForeignKey('crm_contacts.id', ondelete='SET NULL'),
                  nullable=True, index=True),
        sa.Column('followup_type', sa.String(30), nullable=False),
        sa.Column('scheduled_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('timezone', sa.String(50), nullable=False,
                  server_default='UTC'),
        sa.Column('status', sa.String(30), nullable=False,
                  server_default='scheduled'),
        sa.Column('attempt_count', sa.Integer, nullable=False, server_default='0'),
        sa.Column('max_attempts', sa.Integer, nullable=False, server_default='3'),
        sa.Column('stop_conditions_met', sa.JSON, nullable=True),
        sa.Column('stop_reason', sa.Text, nullable=True),
        sa.Column('last_attempt_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('next_retry_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint(
            "followup_type IN ('initial','nurture','reengagement',"
            "'meeting_request','proposal','custom')",
            name='ck_followup_type'),
        sa.CheckConstraint(
            "status IN ('scheduled','pending','sent','delivered',"
            "'replied','converted','stopped','failed','cancelled')",
            name='ck_followup_status'),
    )
    op.create_index('ix_followup_schedules_project_status',
                    'followup_schedules', ['project_id', 'status'])
    op.create_index('ix_followup_schedules_project_prospect',
                    'followup_schedules', ['project_id', 'prospect_id'])
    op.create_index('ix_followup_schedules_scheduled',
                    'followup_schedules', ['scheduled_at'])

    # Conversation intelligence
    op.create_table(
        'conversation_intelligence',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('prospect_id', sa.String(36),
                  sa.ForeignKey('prospects.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('contact_id', sa.String(36),
                  sa.ForeignKey('crm_contacts.id', ondelete='SET NULL'),
                  nullable=True, index=True),
        sa.Column('message_id', sa.String(36),
                  sa.ForeignKey('sales_messages.id', ondelete='SET NULL'),
                  nullable=True, index=True),
        sa.Column('response_type', sa.String(30), nullable=False),
        sa.Column('confidence', sa.Numeric(5, 4), nullable=False),
        sa.Column('classification_reasoning', sa.Text, nullable=True),
        sa.Column('original_message', sa.Text, nullable=False),
        sa.Column('extracted_intent', sa.String(200), nullable=True),
        sa.Column('sentiment_score', sa.Numeric(5, 2), nullable=True),
        sa.Column('requires_human_review', sa.Boolean, nullable=False,
                  server_default='false'),
        sa.Column('review_reason', sa.Text, nullable=True),
        sa.Column('routed_to', sa.String(100), nullable=True),
        sa.Column('actions_taken', sa.JSON, nullable=True),
        sa.Column('lifecycle_update', sa.String(30), nullable=True),
        sa.Column('followup_created', sa.Boolean, nullable=False,
                  server_default='false'),
        sa.Column('classified_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint(
            "response_type IN ('positive_interest','negative_response',"
            "'objection','information_request','meeting_request',"
            "'pricing_inquiry','unsubscribe','complaint','uncertain')",
            name='ck_conversation_response_type'),
    )
    op.create_index('ix_conversation_intelligence_project_prospect',
                    'conversation_intelligence', ['project_id', 'prospect_id'])
    op.create_index('ix_conversation_intelligence_project_type',
                    'conversation_intelligence', ['project_id', 'response_type'])

    # Pipeline stages
    op.create_table(
        'pipeline_stages',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('prospect_id', sa.String(36),
                  sa.ForeignKey('prospects.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('current_stage', sa.String(30), nullable=False),
        sa.Column('previous_stage', sa.String(30), nullable=True),
        sa.Column('stage_entered_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('evidence_json', sa.JSON, nullable=True),
        sa.Column('confidence', sa.Numeric(5, 4), nullable=False),
        sa.Column('next_best_action', sa.Text, nullable=True),
        sa.Column('stalled_reason', sa.Text, nullable=True),
        sa.Column('time_in_stage_hours', sa.Numeric(8, 2), nullable=True),
        sa.Column('conversion_probability', sa.Numeric(5, 4), nullable=True),
        sa.Column('churn_risk', sa.Numeric(5, 4), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint(
            "current_stage IN ('qualification','contacted','engaged',"
            "'opportunity','negotiation','converted','lost','reopened')",
            name='ck_pipeline_stage'),
    )
    op.create_index('ix_pipeline_stages_project_stage',
                    'pipeline_stages', ['project_id', 'current_stage'])
    op.create_index('ix_pipeline_stages_project_prospect',
                    'pipeline_stages', ['project_id', 'prospect_id'])

    # Sales outcomes
    op.create_table(
        'sales_outcomes',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36),
                  sa.ForeignKey('projects.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('prospect_id', sa.String(36),
                  sa.ForeignKey('prospects.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('contact_id', sa.String(36),
                  sa.ForeignKey('crm_contacts.id', ondelete='SET NULL'),
                  nullable=True, index=True),
        sa.Column('campaign_id', sa.String(36),
                  sa.ForeignKey('campaigns.id', ondelete='SET NULL'),
                  nullable=True, index=True),
        sa.Column('message_id', sa.String(36),
                  sa.ForeignKey('sales_messages.id', ondelete='SET NULL'),
                  nullable=True, index=True),
        sa.Column('outcome_type', sa.String(30), nullable=False),
        sa.Column('outcome_value', sa.Numeric(12, 2), nullable=True),
        sa.Column('outcome_details', sa.JSON, nullable=True),
        sa.Column('attributed_to', sa.String(100), nullable=True),
        sa.Column('attribution_confidence', sa.Numeric(5, 4), nullable=True),
        sa.Column('learning_record_id', sa.String(36),
                  sa.ForeignKey('learning_records.id', ondelete='SET NULL'),
                  nullable=True, index=True),
        sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint(
            "outcome_type IN ('conversion','lost','reopened','meeting_booked',"
            "'proposal_sent','negotiation_started','churn_risk')",
            name='ck_sales_outcome_type'),
    )
    op.create_index('ix_sales_outcomes_project_outcome',
                    'sales_outcomes', ['project_id', 'outcome_type'])
    op.create_index('ix_sales_outcomes_project_prospect',
                    'sales_outcomes', ['project_id', 'prospect_id'])


def downgrade() -> None:
    op.drop_table('sales_outcomes')
    op.drop_table('pipeline_stages')
    op.drop_table('conversation_intelligence')
    op.drop_table('followup_schedules')
    op.drop_table('message_experiments')
    op.drop_table('sales_messages')
    op.drop_table('lead_scores')

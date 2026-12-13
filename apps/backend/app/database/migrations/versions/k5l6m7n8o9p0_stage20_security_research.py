"""Stage 20: Full-Spectrum Cybersecurity Intelligence & Security Research

Revision ID: k5l6m7n8o9p0
Revises: j4k5l6m7n8o9
Create Date: 2025-12-13 18:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'k5l6m7n8o9p0'
down_revision = 'j4k5l6m7n8o9'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Security Lab Environments (no dependencies)
    op.create_table(
        'security_lab_environments',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('environment_type', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=20), server_default='provisioning', nullable=False),
        sa.Column('isolation_level', sa.String(length=20), server_default='high', nullable=False),
        sa.Column('network_isolated', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('has_production_credentials', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('resource_limits_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=True),
        sa.Column('configuration_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=True),
        sa.Column('created_by', sa.String(length=120), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("environment_type IN ('docker_container','virtual_machine','bare_metal','cloud_instance','local_process')", name='ck_sec_lab_env_type'),
        sa.CheckConstraint("status IN ('provisioning','active','paused','stopped','destroyed','error','expired')", name='ck_sec_lab_env_status'),
        sa.CheckConstraint("isolation_level IN ('low','medium','high','maximum')", name='ck_sec_lab_env_isolation'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_lab_env_status', 'security_lab_environments', ['project_id', 'status'], unique=False)
    op.create_index(op.f('ix_security_lab_environments_project_id'), 'security_lab_environments', ['project_id'], unique=False)

    # Security Lab Snapshots (depends on lab environments)
    op.create_table(
        'security_lab_snapshots',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=False),
        sa.Column('environment_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('snapshot_type', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=20), server_default='creating', nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=True),
        sa.Column('checksum', sa.String(length=64), nullable=True),
        sa.Column('created_by', sa.String(length=120), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("snapshot_type IN ('full_system','filesystem','memory','network_state','application_state','database_state')", name='ck_sec_lab_snapshot_type'),
        sa.CheckConstraint("status IN ('creating','ready','restoring','failed','deleted')", name='ck_sec_lab_snapshot_status'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['environment_id'], ['security_lab_environments.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_lab_snapshot_env', 'security_lab_snapshots', ['environment_id'], unique=False)
    op.create_index(op.f('ix_security_lab_snapshots_project_id'), 'security_lab_snapshots', ['project_id'], unique=False)

    # Security Offensive Engagements (depends on authorization scopes)
    op.create_table(
        'security_offensive_engagements',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=False),
        sa.Column('scope_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('engagement_type', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=20), server_default='draft', nullable=False),
        sa.Column('authorization_document', sa.Text(), nullable=True),
        sa.Column('authorized_targets_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('excluded_targets_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('permitted_activities_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('resource_limits_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=True),
        sa.Column('kill_switch_enabled', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by', sa.String(length=120), nullable=False),
        sa.Column('approved_by', sa.String(length=120), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("engagement_type IN ('penetration_test','vulnerability_assessment','red_team','bug_bounty','security_research','exploit_development')", name='ck_sec_offensive_engagement_type'),
        sa.CheckConstraint("status IN ('draft','authorized','active','paused','completed','cancelled','expired','terminated')", name='ck_sec_offensive_engagement_status'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['scope_id'], ['security_authorization_scopes.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_offensive_engagement_status', 'security_offensive_engagements', ['project_id', 'status'], unique=False)
    op.create_index('ix_sec_offensive_engagement_scope', 'security_offensive_engagements', ['scope_id'], unique=False)
    op.create_index(op.f('ix_security_offensive_engagements_project_id'), 'security_offensive_engagements', ['project_id'], unique=False)

    # Security Attack Paths (depends on inventory assets)
    op.create_table(
        'security_attack_paths',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=300), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('path_type', sa.String(length=50), nullable=False),
        sa.Column('confidence', sa.String(length=20), server_default='theoretical', nullable=False),
        sa.Column('risk_score', sa.Numeric(precision=5, scale=2), server_default='0.0', nullable=False),
        sa.Column('steps_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('entry_point_id', sa.String(length=36), nullable=True),
        sa.Column('target_asset_id', sa.String(length=36), nullable=True),
        sa.Column('vulnerabilities_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('mitigations_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('evidence_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=True),
        sa.Column('created_by', sa.String(length=120), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("path_type IN ('network','application','supply_chain','insider_threat','physical','social_engineering')", name='ck_sec_attack_path_type'),
        sa.CheckConstraint("confidence IN ('verified','inferred','theoretical','speculative')", name='ck_sec_attack_path_confidence'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['entry_point_id'], ['security_inventory_assets.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['target_asset_id'], ['security_inventory_assets.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_attack_path_risk', 'security_attack_paths', ['project_id', 'risk_score'], unique=False)
    op.create_index(op.f('ix_security_attack_paths_project_id'), 'security_attack_paths', ['project_id'], unique=False)

    # Security Vulnerability Chains (depends on attack paths)
    op.create_table(
        'security_vulnerability_chains',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=300), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('chain_type', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=20), server_default='identified', nullable=False),
        sa.Column('severity', sa.String(length=12), server_default='unknown', nullable=False),
        sa.Column('vulnerabilities_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('attack_path_id', sa.String(length=36), nullable=True),
        sa.Column('impact_assessment_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=True),
        sa.Column('mitigation_steps_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('evidence_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=True),
        sa.Column('created_by', sa.String(length=120), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("chain_type IN ('privilege_escalation','lateral_movement','data_exfiltration','persistence','command_and_control','defense_evasion')", name='ck_sec_vuln_chain_type'),
        sa.CheckConstraint("status IN ('identified','analyzed','validated','mitigated','accepted')", name='ck_sec_vuln_chain_status'),
        sa.CheckConstraint("severity IN ('critical','high','medium','low','none','unknown')", name='ck_sec_vuln_chain_severity'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['attack_path_id'], ['security_attack_paths.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_vuln_chain_status', 'security_vulnerability_chains', ['project_id', 'status'], unique=False)
    op.create_index(op.f('ix_security_vulnerability_chains_project_id'), 'security_vulnerability_chains', ['project_id'], unique=False)

    # Security Remediation Plans (depends on findings and risk items)
    op.create_table(
        'security_remediation_plans',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=300), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('plan_type', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=20), server_default='draft', nullable=False),
        sa.Column('priority', sa.String(length=10), server_default='medium', nullable=False),
        sa.Column('target_finding_id', sa.String(length=36), nullable=True),
        sa.Column('target_risk_item_id', sa.String(length=36), nullable=True),
        sa.Column('remediation_steps_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('rollback_procedure_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=True),
        sa.Column('test_results_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=True),
        sa.Column('verification_status', sa.String(length=20), server_default='pending', nullable=False),
        sa.Column('approved_by', sa.String(length=120), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_by', sa.String(length=120), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by', sa.String(length=120), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("plan_type IN ('patch','configuration_change','network_segmentation','access_control','monitoring_enhancement','incident_response')", name='ck_sec_remediation_plan_type'),
        sa.CheckConstraint("status IN ('draft','pending_approval','approved','in_progress','testing','verified','failed','rolled_back','completed')", name='ck_sec_remediation_plan_status'),
        sa.CheckConstraint("priority IN ('low','medium','high','critical')", name='ck_sec_remediation_plan_priority'),
        sa.CheckConstraint("verification_status IN ('pending','passed','failed','skipped')", name='ck_sec_remediation_plan_verification'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['target_finding_id'], ['security_findings.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['target_risk_item_id'], ['security_risk_items.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_remediation_plan_status', 'security_remediation_plans', ['project_id', 'status'], unique=False)
    op.create_index(op.f('ix_security_remediation_plans_project_id'), 'security_remediation_plans', ['project_id'], unique=False)

    # Security Threat Hunts (no dependencies)
    op.create_table(
        'security_threat_hunts',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=300), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('hunt_type', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=20), server_default='planned', nullable=False),
        sa.Column('hypothesis', sa.Text(), nullable=True),
        sa.Column('scope_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=True),
        sa.Column('queries_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('findings_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('evidence_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=True),
        sa.Column('confidence', sa.String(length=20), server_default='low', nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by', sa.String(length=120), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("hunt_type IN ('ioc_hunting','behavioral_analysis','log_correlation','anomaly_detection','forensic_investigation','threat_intel_validation')", name='ck_sec_threat_hunt_type'),
        sa.CheckConstraint("status IN ('planned','active','paused','completed','cancelled','requires_review')", name='ck_sec_threat_hunt_status'),
        sa.CheckConstraint("confidence IN ('high','medium','low')", name='ck_sec_threat_hunt_confidence'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_threat_hunt_status', 'security_threat_hunts', ['project_id', 'status'], unique=False)
    op.create_index(op.f('ix_security_threat_hunts_project_id'), 'security_threat_hunts', ['project_id'], unique=False)

    # Security IoCs (no dependencies)
    op.create_table(
        'security_iocs',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=False),
        sa.Column('ioc_type', sa.String(length=50), nullable=False),
        sa.Column('value', sa.String(length=500), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('source', sa.String(length=100), nullable=False),
        sa.Column('source_reference', sa.String(length=500), nullable=True),
        sa.Column('confidence', sa.String(length=20), server_default='medium', nullable=False),
        sa.Column('first_seen', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_seen', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expiration_date', sa.DateTime(timezone=True), nullable=True),
        sa.Column('tags_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False),
        sa.Column('metadata_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("ioc_type IN ('ip_address','domain','url','file_hash','email','registry_key','process_name','mutex','cve_id')", name='ck_sec_ioc_type'),
        sa.CheckConstraint("confidence IN ('high','medium','low','unverified')", name='ck_sec_ioc_confidence'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('project_id', 'ioc_type', 'value', name='uq_sec_ioc_dedup')
    )
    op.create_index('ix_sec_ioc_value', 'security_iocs', ['project_id', 'ioc_type', 'value'], unique=False)
    op.create_index('ix_sec_ioc_active', 'security_iocs', ['project_id', 'is_active'], unique=False)
    op.create_index(op.f('ix_security_iocs_project_id'), 'security_iocs', ['project_id'], unique=False)

    # Security Research Cases (depends on offensive engagements)
    op.create_table(
        'security_research_cases',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=False),
        sa.Column('case_type', sa.String(length=50), nullable=False),
        sa.Column('title', sa.String(length=300), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('status', sa.String(length=20), server_default='draft', nullable=False),
        sa.Column('priority', sa.String(length=10), server_default='medium', nullable=False),
        sa.Column('assigned_to', sa.String(length=120), nullable=True),
        sa.Column('created_by', sa.String(length=120), nullable=False),
        sa.Column('scope_id', sa.String(length=36), nullable=True),
        sa.Column('engagement_id', sa.String(length=36), nullable=True),
        sa.Column('metadata_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("case_type IN ('vulnerability_research','threat_hunting','incident_response','penetration_test','security_audit','forensic_analysis','malware_analysis','threat_intelligence')", name='ck_sec_research_case_type'),
        sa.CheckConstraint("status IN ('draft','active','paused','completed','cancelled','blocked','requires_review')", name='ck_sec_research_case_status'),
        sa.CheckConstraint("priority IN ('low','medium','high','critical')", name='ck_sec_research_case_priority'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['scope_id'], ['security_authorization_scopes.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['engagement_id'], ['security_offensive_engagements.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_research_case_status', 'security_research_cases', ['project_id', 'status'], unique=False)
    op.create_index('ix_sec_research_case_type', 'security_research_cases', ['project_id', 'case_type'], unique=False)
    op.create_index(op.f('ix_security_research_cases_project_id'), 'security_research_cases', ['project_id'], unique=False)

    # Security Research Evidence (depends on research cases)
    op.create_table(
        'security_research_evidence',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=False),
        sa.Column('case_id', sa.String(length=36), nullable=False),
        sa.Column('evidence_type', sa.String(length=50), nullable=False),
        sa.Column('title', sa.String(length=300), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('content_hash', sa.String(length=64), nullable=True),
        sa.Column('source_type', sa.String(length=50), nullable=False),
        sa.Column('source_reference', sa.String(length=500), nullable=True),
        sa.Column('collected_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('collected_by', sa.String(length=120), nullable=False),
        sa.Column('confidence', sa.String(length=20), server_default='medium', nullable=False),
        sa.Column('validation_status', sa.String(length=20), server_default='unverified', nullable=False),
        sa.Column('validated_by', sa.String(length=120), nullable=True),
        sa.Column('validated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('metadata_json', sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("evidence_type IN ('log','packet_capture','screenshot','file_hash','ioc','vulnerability_proof','configuration_snapshot','memory_dump','network_traffic','system_artifact','external_report')", name='ck_sec_research_evidence_type'),
        sa.CheckConstraint("confidence IN ('high','medium','low','unverified')", name='ck_sec_research_evidence_confidence'),
        sa.CheckConstraint("validation_status IN ('unverified','validated','rejected','superseded')", name='ck_sec_research_evidence_validation'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['case_id'], ['security_research_cases.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sec_research_evidence_case', 'security_research_evidence', ['case_id'], unique=False)
    op.create_index('ix_sec_research_evidence_type', 'security_research_evidence', ['project_id', 'evidence_type'], unique=False)
    op.create_index(op.f('ix_security_research_evidence_project_id'), 'security_research_evidence', ['project_id'], unique=False)


def downgrade() -> None:
    # Drop tables in reverse order
    op.drop_table('security_research_evidence')
    op.drop_table('security_research_cases')
    op.drop_table('security_iocs')
    op.drop_table('security_threat_hunts')
    op.drop_table('security_remediation_plans')
    op.drop_table('security_vulnerability_chains')
    op.drop_table('security_attack_paths')
    op.drop_table('security_offensive_engagements')
    op.drop_table('security_lab_snapshots')
    op.drop_table('security_lab_environments')

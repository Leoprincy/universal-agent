"""Stage 20: Full-Spectrum Cybersecurity Intelligence & Security Research Models.

This module defines the database models for the comprehensive cybersecurity
research platform, extending Stage 14's existing security infrastructure.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from app.database.models import Base


class SecurityResearchCase(Base):
    """Research case for tracking security research activities."""

    __tablename__ = "security_research_cases"

    CASE_TYPES = (
        "vulnerability_research", "threat_hunting", "incident_response",
        "penetration_test", "security_audit", "forensic_analysis",
        "malware_analysis", "threat_intelligence",
    )

    STATUSES = (
        "draft", "active", "paused", "completed", "cancelled",
        "blocked", "requires_review",
    )

    PRIORITIES = ("low", "medium", "high", "critical")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    case_type: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", server_default="draft")
    priority: Mapped[str] = mapped_column(
        String(10), nullable=False, default="medium", server_default="medium")
    assigned_to: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    scope_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("security_authorization_scopes.id", ondelete="SET NULL"),
        nullable=True, index=True)
    engagement_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("security_offensive_engagements.id", ondelete="SET NULL"),
        nullable=True, index=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "case_type IN ('vulnerability_research','threat_hunting',"
            "'incident_response','penetration_test','security_audit',"
            "'forensic_analysis','malware_analysis','threat_intelligence')",
            name="ck_sec_research_case_type"),
        CheckConstraint(
            "status IN ('draft','active','paused','completed','cancelled',"
            "'blocked','requires_review')",
            name="ck_sec_research_case_status"),
        CheckConstraint(
            "priority IN ('low','medium','high','critical')",
            name="ck_sec_research_case_priority"),
        Index("ix_sec_research_case_status", "project_id", "status"),
        Index("ix_sec_research_case_type", "project_id", "case_type"),
    )


class SecurityResearchEvidence(Base):
    """Evidence tracking for security research cases."""

    __tablename__ = "security_research_evidence"

    EVIDENCE_TYPES = (
        "log", "packet_capture", "screenshot", "file_hash", "ioc",
        "vulnerability_proof", "configuration_snapshot", "memory_dump",
        "network_traffic", "system_artifact", "external_report",
    )

    CONFIDENCE_LEVELS = ("high", "medium", "low", "unverified")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("security_research_cases.id", ondelete="CASCADE"),
        nullable=False, index=True)
    evidence_type: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    content_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)
    source_reference: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc), nullable=False)
    collected_by: Mapped[str] = mapped_column(String(120), nullable=False)
    confidence: Mapped[str] = mapped_column(
        String(20), nullable=False, default="medium", server_default="medium")
    validation_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unverified", server_default="unverified")
    validated_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    validated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "evidence_type IN ('log','packet_capture','screenshot','file_hash',"
            "'ioc','vulnerability_proof','configuration_snapshot','memory_dump',"
            "'network_traffic','system_artifact','external_report')",
            name="ck_sec_research_evidence_type"),
        CheckConstraint(
            "confidence IN ('high','medium','low','unverified')",
            name="ck_sec_research_evidence_confidence"),
        CheckConstraint(
            "validation_status IN ('unverified','validated','rejected','superseded')",
            name="ck_sec_research_evidence_validation"),
        Index("ix_sec_research_evidence_case", "case_id"),
        Index("ix_sec_research_evidence_type", "project_id", "evidence_type"),
    )


class SecurityLabEnvironment(Base):
    """Isolated research laboratory environment."""

    __tablename__ = "security_lab_environments"

    ENV_TYPES = (
        "docker_container", "virtual_machine", "bare_metal",
        "cloud_instance", "local_process",
    )

    STATUSES = (
        "provisioning", "active", "paused", "stopped", "destroyed",
        "error", "expired",
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    environment_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="provisioning", server_default="provisioning")
    isolation_level: Mapped[str] = mapped_column(
        String(20), nullable=False, default="high", server_default="high")
    network_isolated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true")
    has_production_credentials: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false")
    resource_limits_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    configuration_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "environment_type IN ('docker_container','virtual_machine',"
            "'bare_metal','cloud_instance','local_process')",
            name="ck_sec_lab_env_type"),
        CheckConstraint(
            "status IN ('provisioning','active','paused','stopped','destroyed',"
            "'error','expired')",
            name="ck_sec_lab_env_status"),
        CheckConstraint(
            "isolation_level IN ('low','medium','high','maximum')",
            name="ck_sec_lab_env_isolation"),
        Index("ix_sec_lab_env_status", "project_id", "status"),
    )


class SecurityLabSnapshot(Base):
    """Snapshots of lab environments for restoration."""

    __tablename__ = "security_lab_snapshots"

    SNAPSHOT_TYPES = (
        "full_system", "filesystem", "memory", "network_state",
        "application_state", "database_state",
    )

    STATUSES = ("creating", "ready", "restoring", "failed", "deleted")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    environment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("security_lab_environments.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    snapshot_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="creating", server_default="creating")
    size_bytes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    checksum: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "snapshot_type IN ('full_system','filesystem','memory',"
            "'network_state','application_state','database_state')",
            name="ck_sec_lab_snapshot_type"),
        CheckConstraint(
            "status IN ('creating','ready','restoring','failed','deleted')",
            name="ck_sec_lab_snapshot_status"),
        Index("ix_sec_lab_snapshot_env", "environment_id"),
    )


class SecurityOffensiveEngagement(Base):
    """Authorized offensive security research engagement."""

    __tablename__ = "security_offensive_engagements"

    ENGAGEMENT_TYPES = (
        "penetration_test", "vulnerability_assessment", "red_team",
        "bug_bounty", "security_research", "exploit_development",
    )

    STATUSES = (
        "draft", "authorized", "active", "paused", "completed",
        "cancelled", "expired", "terminated",
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    scope_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("security_authorization_scopes.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    engagement_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", server_default="draft")
    authorization_document: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    authorized_targets_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    excluded_targets_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    permitted_activities_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    resource_limits_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    kill_switch_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true")
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    approved_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "engagement_type IN ('penetration_test','vulnerability_assessment',"
            "'red_team','bug_bounty','security_research','exploit_development')",
            name="ck_sec_offensive_engagement_type"),
        CheckConstraint(
            "status IN ('draft','authorized','active','paused','completed',"
            "'cancelled','expired','terminated')",
            name="ck_sec_offensive_engagement_status"),
        Index("ix_sec_offensive_engagement_status", "project_id", "status"),
        Index("ix_sec_offensive_engagement_scope", "scope_id"),
    )


class SecurityAttackPath(Base):
    """Attack path modeling and analysis."""

    __tablename__ = "security_attack_paths"

    PATH_TYPES = (
        "network", "application", "supply_chain", "insider_threat",
        "physical", "social_engineering",
    )

    CONFIDENCE_LEVELS = ("verified", "inferred", "theoretical", "speculative")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    path_type: Mapped[str] = mapped_column(String(50), nullable=False)
    confidence: Mapped[str] = mapped_column(
        String(20), nullable=False, default="theoretical", server_default="theoretical")
    risk_score: Mapped[float] = mapped_column(
        Numeric(5, 2), nullable=False, default=0.0, server_default="0.0")
    steps_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    entry_point_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("security_inventory_assets.id", ondelete="SET NULL"),
        nullable=True)
    target_asset_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("security_inventory_assets.id", ondelete="SET NULL"),
        nullable=True)
    vulnerabilities_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    mitigations_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "path_type IN ('network','application','supply_chain','insider_threat',"
            "'physical','social_engineering')",
            name="ck_sec_attack_path_type"),
        CheckConstraint(
            "confidence IN ('verified','inferred','theoretical','speculative')",
            name="ck_sec_attack_path_confidence"),
        Index("ix_sec_attack_path_risk", "project_id", "risk_score"),
    )


class SecurityVulnerabilityChain(Base):
    """Vulnerability chaining and relationship analysis."""

    __tablename__ = "security_vulnerability_chains"

    CHAIN_TYPES = (
        "privilege_escalation", "lateral_movement", "data_exfiltration",
        "persistence", "command_and_control", "defense_evasion",
    )

    STATUSES = ("identified", "analyzed", "validated", "mitigated", "accepted")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    chain_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="identified", server_default="identified")
    severity: Mapped[str] = mapped_column(
        String(12), nullable=False, default="unknown", server_default="unknown")
    vulnerabilities_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    attack_path_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("security_attack_paths.id", ondelete="SET NULL"),
        nullable=True, index=True)
    impact_assessment_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    mitigation_steps_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "chain_type IN ('privilege_escalation','lateral_movement',"
            "'data_exfiltration','persistence','command_and_control',"
            "'defense_evasion')",
            name="ck_sec_vuln_chain_type"),
        CheckConstraint(
            "status IN ('identified','analyzed','validated','mitigated','accepted')",
            name="ck_sec_vuln_chain_status"),
        CheckConstraint(
            "severity IN ('critical','high','medium','low','none','unknown')",
            name="ck_sec_vuln_chain_severity"),
        Index("ix_sec_vuln_chain_status", "project_id", "status"),
    )


class SecurityRemediationPlan(Base):
    """Remediation automation plans and tracking."""

    __tablename__ = "security_remediation_plans"

    PLAN_TYPES = (
        "patch", "configuration_change", "network_segmentation",
        "access_control", "monitoring_enhancement", "incident_response",
    )

    STATUSES = (
        "draft", "pending_approval", "approved", "in_progress",
        "testing", "verified", "failed", "rolled_back", "completed",
    )

    PRIORITIES = ("low", "medium", "high", "critical")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    plan_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", server_default="draft")
    priority: Mapped[str] = mapped_column(
        String(10), nullable=False, default="medium", server_default="medium")
    target_finding_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("security_findings.id", ondelete="SET NULL"),
        nullable=True, index=True)
    target_risk_item_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("security_risk_items.id", ondelete="SET NULL"),
        nullable=True, index=True)
    remediation_steps_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    rollback_procedure_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    test_results_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending")
    approved_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    completed_by: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "plan_type IN ('patch','configuration_change','network_segmentation',"
            "'access_control','monitoring_enhancement','incident_response')",
            name="ck_sec_remediation_plan_type"),
        CheckConstraint(
            "status IN ('draft','pending_approval','approved','in_progress',"
            "'testing','verified','failed','rolled_back','completed')",
            name="ck_sec_remediation_plan_status"),
        CheckConstraint(
            "priority IN ('low','medium','high','critical')",
            name="ck_sec_remediation_plan_priority"),
        CheckConstraint(
            "verification_status IN ('pending','passed','failed','skipped')",
            name="ck_sec_remediation_plan_verification"),
        Index("ix_sec_remediation_plan_status", "project_id", "status"),
    )


class SecurityThreatHunt(Base):
    """Threat hunting sessions and findings."""

    __tablename__ = "security_threat_hunts"

    HUNT_TYPES = (
        "ioc_hunting", "behavioral_analysis", "log_correlation",
        "anomaly_detection", "forensic_investigation", "threat_intel_validation",
    )

    STATUSES = (
        "planned", "active", "paused", "completed", "cancelled",
        "requires_review",
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    hunt_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="planned", server_default="planned")
    hypothesis: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    scope_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    queries_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    findings_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    evidence_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    confidence: Mapped[str] = mapped_column(
        String(20), nullable=False, default="low", server_default="low")
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "hunt_type IN ('ioc_hunting','behavioral_analysis','log_correlation',"
            "'anomaly_detection','forensic_investigation','threat_intel_validation')",
            name="ck_sec_threat_hunt_type"),
        CheckConstraint(
            "status IN ('planned','active','paused','completed','cancelled',"
            "'requires_review')",
            name="ck_sec_threat_hunt_status"),
        CheckConstraint(
            "confidence IN ('high','medium','low')",
            name="ck_sec_threat_hunt_confidence"),
        Index("ix_sec_threat_hunt_status", "project_id", "status"),
    )


class SecurityIoC(Base):
    """Indicators of Compromise for threat hunting."""

    __tablename__ = "security_iocs"

    IOC_TYPES = (
        "ip_address", "domain", "url", "file_hash", "email",
        "registry_key", "process_name", "mutex", "cve_id",
    )

    CONFIDENCE_LEVELS = ("high", "medium", "low", "unverified")

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True)
    ioc_type: Mapped[str] = mapped_column(String(50), nullable=False)
    value: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    source_reference: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    confidence: Mapped[str] = mapped_column(
        String(20), nullable=False, default="medium", server_default="medium")
    first_seen: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    last_seen: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    expiration_date: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)
    tags_json: Mapped[list[Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "ioc_type IN ('ip_address','domain','url','file_hash','email',"
            "'registry_key','process_name','mutex','cve_id')",
            name="ck_sec_ioc_type"),
        CheckConstraint(
            "confidence IN ('high','medium','low','unverified')",
            name="ck_sec_ioc_confidence"),
        UniqueConstraint("project_id", "ioc_type", "value",
                        name="uq_sec_ioc_dedup"),
        Index("ix_sec_ioc_value", "project_id", "ioc_type", "value"),
        Index("ix_sec_ioc_active", "project_id", "is_active"),
    )

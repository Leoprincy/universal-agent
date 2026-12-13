"""Tests for Stage 20: Full-Spectrum Cybersecurity Intelligence & Security Research."""

from __future__ import annotations

import asyncio
import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock, patch
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.models import (
    Base,
    Project,
    SecurityResearchCase,
    SecurityResearchEvidence,
    SecurityLabEnvironment,
    SecurityLabSnapshot,
    SecurityOffensiveEngagement,
    SecurityAttackPath,
    SecurityVulnerabilityChain,
    SecurityRemediationPlan,
    SecurityThreatHunt,
    SecurityIoC,
    SecurityAuthorizationScope,
)
from app.services.security_research import SecurityResearchService
from app.services.threat_hunting import ThreatHuntingService
from app.services.remediation import RemediationService
from app.services.offensive_security import OffensiveSecurityService
from app.services.lab_environment import LabEnvironmentService
from app.services.vulnerability_analysis import VulnerabilityAnalysisService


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
        name="Test Security Project",
        slug="test-security-project",
        category="security",
        description="Project for security research testing",
    )
    db_session.add(project)
    db_session.commit()
    return project


@pytest.fixture
def sample_scope(db_session, sample_project):
    """Create a sample authorization scope for testing."""
    scope = SecurityAuthorizationScope(
        id="test-scope-1",
        project_id=sample_project.id,
        name="Test Scope",
        status="active",
        authorized_targets_json=[{"type": "domain", "value": "example.com"}],
        permitted_types_json=["web_application", "api"],
        prohibited_types_json=[],
        authorization_ref="TEST-2024-001",
        valid_from=datetime.now(timezone.utc) - timedelta(days=1),
        expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        max_requests_per_minute=30,
        max_concurrent_jobs=2,
        allowed_windows_json=None,
        notes="Test authorization scope",
        created_by="test-user",
    )
    db_session.add(scope)
    db_session.commit()
    return scope


class TestSecurityResearchService:
    """Tests for security research case management."""

    def test_create_research_case(self, db_session, sample_project):
        """Test creating a research case."""
        service = SecurityResearchService(db_session)

        case = service.create_case(
            project_id=sample_project.id,
            case_type="vulnerability_research",
            title="Test Vulnerability Research",
            description="Researching test vulnerability",
            priority="high",
            created_by="test-user",
        )

        assert case.id is not None
        assert case.case_type == "vulnerability_research"
        assert case.status == "draft"
        assert case.priority == "high"

    def test_list_research_cases(self, db_session, sample_project):
        """Test listing research cases."""
        service = SecurityResearchService(db_session)

        # Create multiple cases
        service.create_case(
            project_id=sample_project.id,
            case_type="vulnerability_research",
            title="Case 1",
            created_by="test-user",
        )
        service.create_case(
            project_id=sample_project.id,
            case_type="threat_hunting",
            title="Case 2",
            created_by="test-user",
        )

        cases = service.list_cases(project_id=sample_project.id)
        assert len(cases) == 2

        # Filter by type
        vuln_cases = service.list_cases(
            project_id=sample_project.id,
            case_type="vulnerability_research",
        )
        assert len(vuln_cases) == 1

    def test_update_research_case(self, db_session, sample_project):
        """Test updating a research case."""
        service = SecurityResearchService(db_session)

        case = service.create_case(
            project_id=sample_project.id,
            case_type="vulnerability_research",
            title="Test Case",
            created_by="test-user",
        )

        # Update status
        updated = service.update_case(
            case_id=case.id,
            project_id=sample_project.id,
            updates={"status": "active"},
            updated_by="test-user",
        )

        assert updated.status == "active"
        assert updated.started_at is not None

    def test_add_evidence(self, db_session, sample_project):
        """Test adding evidence to a case."""
        service = SecurityResearchService(db_session)

        case = service.create_case(
            project_id=sample_project.id,
            case_type="vulnerability_research",
            title="Test Case",
            created_by="test-user",
        )

        evidence = service.add_evidence(
            case_id=case.id,
            project_id=sample_project.id,
            evidence_type="log",
            title="Test Log Evidence",
            description="Log showing vulnerability",
            confidence="high",
            collected_by="test-user",
        )

        assert evidence.id is not None
        assert evidence.evidence_type == "log"
        assert evidence.validation_status == "unverified"

    def test_validate_evidence(self, db_session, sample_project):
        """Test validating evidence."""
        service = SecurityResearchService(db_session)

        case = service.create_case(
            project_id=sample_project.id,
            case_type="vulnerability_research",
            title="Test Case",
            created_by="test-user",
        )

        evidence = service.add_evidence(
            case_id=case.id,
            project_id=sample_project.id,
            evidence_type="log",
            title="Test Evidence",
            collected_by="test-user",
        )

        validated = service.validate_evidence(
            evidence_id=evidence.id,
            project_id=sample_project.id,
            validation_status="validated",
            validated_by="test-user",
            notes="Evidence verified",
        )

        assert validated.validation_status == "validated"
        assert validated.validated_by == "test-user"


class TestThreatHuntingService:
    """Tests for threat hunting service."""

    def test_ingest_ioc(self, db_session, sample_project):
        """Test ingesting an IoC."""
        service = ThreatHuntingService(db_session)

        ioc = service.ingest_ioc(
            project_id=sample_project.id,
            ioc_type="ip_address",
            value="192.168.1.100",
            description="Suspicious IP",
            source="test",
            confidence="high",
        )

        assert ioc.id is not None
        assert ioc.ioc_type == "ip_address"
        assert ioc.value == "192.168.1.100"
        assert ioc.is_active is True

    def test_list_iocs(self, db_session, sample_project):
        """Test listing IoCs."""
        service = ThreatHuntingService(db_session)

        # Ingest multiple IoCs
        service.ingest_ioc(
            project_id=sample_project.id,
            ioc_type="ip_address",
            value="192.168.1.100",
            source="test",
        )
        service.ingest_ioc(
            project_id=sample_project.id,
            ioc_type="domain",
            value="malicious.com",
            source="test",
        )

        iocs = service.list_iocs(project_id=sample_project.id)
        assert len(iocs) == 2

        # Filter by type
        ip_iocs = service.list_iocs(
            project_id=sample_project.id,
            ioc_type="ip_address",
        )
        assert len(ip_iocs) == 1

    def test_create_threat_hunt(self, db_session, sample_project):
        """Test creating a threat hunt."""
        service = ThreatHuntingService(db_session)

        hunt = service.create_hunt(
            project_id=sample_project.id,
            name="Test Hunt",
            hunt_type="ioc_hunting",
            description="Hunting for IoCs",
            hypothesis="Suspicious activity detected",
            created_by="test-user",
        )

        assert hunt.id is not None
        assert hunt.hunt_type == "ioc_hunting"
        assert hunt.status == "planned"

    def test_execute_threat_hunt(self, db_session, sample_project):
        """Test executing a threat hunt."""
        service = ThreatHuntingService(db_session)

        hunt = service.create_hunt(
            project_id=sample_project.id,
            name="Test Hunt",
            hunt_type="ioc_hunting",
            created_by="test-user",
        )

        executed = service.execute_hunt(hunt.id, sample_project.id)

        assert executed.status == "completed"
        assert executed.completed_at is not None
        assert executed.confidence in ("high", "medium", "low")


class TestRemediationService:
    """Tests for remediation automation."""

    def test_create_remediation_plan(self, db_session, sample_project):
        """Test creating a remediation plan."""
        service = RemediationService(db_session)

        plan = service.create_plan(
            project_id=sample_project.id,
            name="Test Remediation",
            plan_type="patch",
            description="Apply security patch",
            priority="high",
            remediation_steps=[
                {"type": "patch", "action": "apply_patch", "target": "test"}
            ],
            created_by="test-user",
        )

        assert plan.id is not None
        assert plan.plan_type == "patch"
        assert plan.status == "draft"

    def test_approve_and_execute_plan(self, db_session, sample_project):
        """Test approving and executing a remediation plan."""
        service = RemediationService(db_session)

        plan = service.create_plan(
            project_id=sample_project.id,
            name="Test Remediation",
            plan_type="patch",
            created_by="test-user",
        )

        # Move to pending approval
        plan = service.update_plan(
            plan_id=plan.id,
            project_id=sample_project.id,
            updates={"status": "pending_approval"},
            updated_by="test-user",
        )

        # Approve
        approved = service.approve_plan(
            plan_id=plan.id,
            project_id=sample_project.id,
            approved_by="test-user",
        )
        assert approved.status == "approved"

        # Execute
        executed = service.execute_plan(
            plan_id=plan.id,
            project_id=sample_project.id,
            executed_by="test-user",
        )
        assert executed.status in ("verified", "failed")

    def test_generate_recommendations(self, db_session, sample_project):
        """Test generating remediation recommendations."""
        service = RemediationService(db_session)

        # Create a mock finding
        from app.database.models import SecurityFinding, SecurityInventoryAsset

        asset = SecurityInventoryAsset(
            id="test-asset-1",
            project_id=sample_project.id,
            asset_type="hostname",
            identifier="test.example.com",
        )
        db_session.add(asset)

        finding = SecurityFinding(
            id="test-finding-1",
            project_id=sample_project.id,
            asset_id=asset.id,
            cve_id="CVE-2024-1234",
            vuln_id="test-vuln-1",
            title="Test Vulnerability",
            severity="high",
            confidence="high",
            status="open",
            source="test",
        )
        db_session.add(finding)
        db_session.commit()

        recommendations = service.generate_recommendations(
            sample_project.id, finding.id
        )

        assert len(recommendations) > 0
        assert any(r["type"] == "patch" for r in recommendations)


class TestOffensiveSecurityService:
    """Tests for offensive security engagements."""

    def test_create_engagement(self, db_session, sample_project, sample_scope):
        """Test creating an offensive security engagement."""
        service = OffensiveSecurityService(db_session)

        engagement = service.create_engagement(
            project_id=sample_project.id,
            scope_id=sample_scope.id,
            name="Test Penetration Test",
            engagement_type="penetration_test",
            description="Authorized penetration test",
            authorized_targets=[{"type": "domain", "value": "example.com"}],
            excluded_targets=["internal.example.com"],
            permitted_activities=["web_application", "api"],
            created_by="test-user",
        )

        assert engagement.id is not None
        assert engagement.engagement_type == "penetration_test"
        assert engagement.status == "draft"
        assert engagement.kill_switch_enabled is True

    def test_authorize_and_start_engagement(self, db_session, sample_project, sample_scope):
        """Test authorizing and starting an engagement."""
        service = OffensiveSecurityService(db_session)

        engagement = service.create_engagement(
            project_id=sample_project.id,
            scope_id=sample_scope.id,
            name="Test Engagement",
            engagement_type="vulnerability_assessment",
            created_by="test-user",
        )

        # Authorize
        authorized = service.authorize_engagement(
            engagement_id=engagement.id,
            project_id=sample_project.id,
            approved_by="test-user",
        )
        assert authorized.status == "authorized"

        # Disable kill switch
        service.disable_kill_switch(
            engagement_id=engagement.id,
            project_id=sample_project.id,
            disabled_by="test-user",
        )

        # Start
        started = service.start_engagement(
            engagement_id=engagement.id,
            project_id=sample_project.id,
            started_by="test-user",
        )
        assert started.status == "active"

    def test_kill_switch_stops_engagement(self, db_session, sample_project, sample_scope):
        """Test that kill switch stops engagement."""
        service = OffensiveSecurityService(db_session)

        engagement = service.create_engagement(
            project_id=sample_project.id,
            scope_id=sample_scope.id,
            name="Test Engagement",
            engagement_type="penetration_test",
            created_by="test-user",
        )

        # Authorize and start
        service.authorize_engagement(
            engagement_id=engagement.id,
            project_id=sample_project.id,
            approved_by="test-user",
        )
        service.disable_kill_switch(
            engagement_id=engagement.id,
            project_id=sample_project.id,
            disabled_by="test-user",
        )
        service.start_engagement(
            engagement_id=engagement.id,
            project_id=sample_project.id,
            started_by="test-user",
        )

        # Enable kill switch
        killed = service.enable_kill_switch(
            engagement_id=engagement.id,
            project_id=sample_project.id,
            enabled_by="test-user",
        )

        assert killed.kill_switch_enabled is True
        assert killed.status == "paused"

    def test_validate_target(self, db_session, sample_project, sample_scope):
        """Test target validation."""
        service = OffensiveSecurityService(db_session)

        engagement = service.create_engagement(
            project_id=sample_project.id,
            scope_id=sample_scope.id,
            name="Test Engagement",
            engagement_type="penetration_test",
            authorized_targets=[{"type": "domain", "value": "example.com"}],
            excluded_targets=["internal.example.com"],
            created_by="test-user",
        )

        # Valid target
        assert service.validate_target(engagement.id, sample_project.id, "example.com") is True
        assert service.validate_target(engagement.id, sample_project.id, "sub.example.com") is True

        # Excluded target
        assert service.validate_target(engagement.id, sample_project.id, "internal.example.com") is False

        # Invalid target
        assert service.validate_target(engagement.id, sample_project.id, "other.com") is False


class TestLabEnvironmentService:
    """Tests for lab environment management."""

    def test_create_environment(self, db_session, sample_project):
        """Test creating a lab environment."""
        service = LabEnvironmentService(db_session)

        env = service.create_environment(
            project_id=sample_project.id,
            name="Test Lab",
            environment_type="docker_container",
            description="Isolated test environment",
            isolation_level="high",
            network_isolated=True,
            has_production_credentials=False,
            created_by="test-user",
        )

        assert env.id is not None
        assert env.environment_type == "docker_container"
        assert env.status == "provisioning"
        assert env.isolation_level == "high"

    def test_activate_and_pause_environment(self, db_session, sample_project):
        """Test activating and pausing an environment."""
        service = LabEnvironmentService(db_session)

        env = service.create_environment(
            project_id=sample_project.id,
            name="Test Lab",
            environment_type="docker_container",
            created_by="test-user",
        )

        # Activate
        activated = service.activate_environment(
            env_id=env.id,
            project_id=sample_project.id,
            activated_by="test-user",
        )
        assert activated.status == "active"

        # Pause
        paused = service.pause_environment(
            env_id=env.id,
            project_id=sample_project.id,
            paused_by="test-user",
        )
        assert paused.status == "paused"

    def test_create_and_restore_snapshot(self, db_session, sample_project):
        """Test creating and restoring a snapshot."""
        service = LabEnvironmentService(db_session)

        env = service.create_environment(
            project_id=sample_project.id,
            name="Test Lab",
            environment_type="docker_container",
            created_by="test-user",
        )

        # Activate environment
        service.activate_environment(
            env_id=env.id,
            project_id=sample_project.id,
            activated_by="test-user",
        )

        # Create snapshot
        snapshot = service.create_snapshot(
            project_id=sample_project.id,
            environment_id=env.id,
            name="Test Snapshot",
            snapshot_type="full_system",
            created_by="test-user",
        )

        assert snapshot.id is not None
        assert snapshot.status == "ready"

        # Restore snapshot
        restored = service.restore_snapshot(
            snapshot_id=snapshot.id,
            project_id=sample_project.id,
            restored_by="test-user",
        )
        assert restored.status == "ready"


class TestVulnerabilityAnalysisService:
    """Tests for vulnerability relationship analysis."""

    def test_create_attack_path(self, db_session, sample_project):
        """Test creating an attack path."""
        service = VulnerabilityAnalysisService(db_session)

        path = service.create_attack_path(
            project_id=sample_project.id,
            name="Test Attack Path",
            path_type="network",
            description="Network-based attack path",
            confidence="inferred",
            steps=[
                {"step": 1, "action": "scan", "target": "example.com"},
                {"step": 2, "action": "exploit", "target": "vulnerable.com"},
            ],
            vulnerabilities=["CVE-2024-1234"],
            created_by="test-user",
        )

        assert path.id is not None
        assert path.path_type == "network"
        assert path.confidence == "inferred"
        assert float(path.risk_score) > 0

    def test_create_vulnerability_chain(self, db_session, sample_project):
        """Test creating a vulnerability chain."""
        service = VulnerabilityAnalysisService(db_session)

        chain = service.create_vulnerability_chain(
            project_id=sample_project.id,
            name="Test Chain",
            chain_type="privilege_escalation",
            description="Privilege escalation chain",
            vulnerabilities=[
                {"cve_id": "CVE-2024-1234", "severity": "high"},
                {"cve_id": "CVE-2024-5678", "severity": "medium"},
            ],
            created_by="test-user",
        )

        assert chain.id is not None
        assert chain.chain_type == "privilege_escalation"
        assert chain.severity == "high"

    def test_analyze_attack_surface(self, db_session, sample_project):
        """Test analyzing attack surface."""
        service = VulnerabilityAnalysisService(db_session)

        # Create some test data
        from app.database.models import SecurityInventoryAsset, SecurityFinding

        asset = SecurityInventoryAsset(
            id="test-asset-1",
            project_id=sample_project.id,
            asset_type="hostname",
            identifier="test.example.com",
        )
        db_session.add(asset)

        finding = SecurityFinding(
            id="test-finding-1",
            project_id=sample_project.id,
            asset_id=asset.id,
            cve_id="CVE-2024-1234",
            vuln_id="test-vuln-1",
            title="Test Vulnerability",
            severity="high",
            confidence="high",
            status="open",
            source="test",
        )
        db_session.add(finding)
        db_session.commit()

        analysis = service.analyze_attack_surface(sample_project.id)

        assert analysis["total_assets"] == 1
        assert analysis["total_findings"] == 1
        assert len(analysis["critical_findings"]) == 1

    def test_find_attack_paths(self, db_session, sample_project):
        """Test finding attack paths."""
        service = VulnerabilityAnalysisService(db_session)

        # Create test assets and relationships
        from app.database.models import SecurityInventoryAsset, SecurityAssetRelationship

        asset1 = SecurityInventoryAsset(
            id="asset-1",
            project_id=sample_project.id,
            asset_type="hostname",
            identifier="web1.example.com",
        )
        asset2 = SecurityInventoryAsset(
            id="asset-2",
            project_id=sample_project.id,
            asset_type="service",
            identifier="db1.example.com",
        )
        db_session.add_all([asset1, asset2])

        rel = SecurityAssetRelationship(
            id="rel-1",
            project_id=sample_project.id,
            source_asset_id="asset-1",
            target_asset_id="asset-2",
            relationship_type="runs_service",
        )
        db_session.add(rel)
        db_session.commit()

        paths = service.find_attack_paths(sample_project.id, max_depth=3)

        assert len(paths) > 0
        assert any("asset-1" in p["path"] for p in paths)


class TestIntegration:
    """Integration tests for the complete security research platform."""

    def test_full_security_research_workflow(self, db_session, sample_project, sample_scope):
        """Test complete security research workflow."""
        # Create research case
        research_service = SecurityResearchService(db_session)
        case = research_service.create_case(
            project_id=sample_project.id,
            case_type="penetration_test",
            title="Full Security Assessment",
            priority="high",
            created_by="test-user",
        )

        # Create offensive engagement
        offensive_service = OffensiveSecurityService(db_session)
        engagement = offensive_service.create_engagement(
            project_id=sample_project.id,
            scope_id=sample_scope.id,
            name="Authorized Assessment",
            engagement_type="penetration_test",
            authorized_targets=[{"type": "domain", "value": "example.com"}],
            created_by="test-user",
        )

        # Link engagement to case
        research_service.update_case(
            case_id=case.id,
            project_id=sample_project.id,
            updates={"engagement_id": engagement.id, "status": "active"},
            updated_by="test-user",
        )

        # Create lab environment
        lab_service = LabEnvironmentService(db_session)
        env = lab_service.create_environment(
            project_id=sample_project.id,
            name="Test Lab",
            environment_type="docker_container",
            created_by="test-user",
        )
        lab_service.activate_environment(
            env_id=env.id,
            project_id=sample_project.id,
            activated_by="test-user",
        )

        # Ingest IoC
        hunting_service = ThreatHuntingService(db_session)
        ioc = hunting_service.ingest_ioc(
            project_id=sample_project.id,
            ioc_type="ip_address",
            value="192.168.1.100",
            source="test",
            confidence="high",
        )

        # Create remediation plan
        remediation_service = RemediationService(db_session)
        plan = remediation_service.create_plan(
            project_id=sample_project.id,
            name="Fix Vulnerability",
            plan_type="patch",
            created_by="test-user",
        )

        # Create attack path
        analysis_service = VulnerabilityAnalysisService(db_session)
        path = analysis_service.create_attack_path(
            project_id=sample_project.id,
            name="Network Attack",
            path_type="network",
            created_by="test-user",
        )

        # Verify all components work together
        assert case.id is not None
        assert engagement.id is not None
        assert env.id is not None
        assert ioc.id is not None
        assert plan.id is not None
        assert path.id is not None

    def test_audit_trail(self, db_session, sample_project):
        """Test that all operations create audit events."""
        from app.database.models import SecurityAuditEvent

        # Perform various operations
        research_service = SecurityResearchService(db_session)
        case = research_service.create_case(
            project_id=sample_project.id,
            case_type="vulnerability_research",
            title="Audit Test",
            created_by="test-user",
        )

        # Check audit events
        events = db_session.execute(
            select(SecurityAuditEvent).where(
                SecurityAuditEvent.project_id == sample_project.id
            )
        ).scalars().all()

        assert len(events) > 0
        assert any(e.event_type == "research_case_created" for e in events)

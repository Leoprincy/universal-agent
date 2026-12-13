"""Defensive threat hunting service.

Implements IoC ingestion, log correlation, behavioral baselines,
anomaly detection, and suspicious activity investigation.
"""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import select, and_, or_, func
from sqlalchemy.orm import Session

from app.database.models import (
    SecurityIoC,
    SecurityThreatHunt,
    SecurityAuditEvent,
    SecurityInventoryAsset,
    SecurityFinding,
    SecurityThreatAlert,
)
from app.core.errors import NotFoundError, ConflictError

logger = logging.getLogger(__name__)


class ThreatHuntingService:
    """Defensive threat hunting service."""

    def __init__(self, session: Session):
        self.session = session

    # ── IoC Management ─────────────────────────────────────────────────────

    def ingest_ioc(
        self,
        project_id: str,
        ioc_type: str,
        value: str,
        description: Optional[str] = None,
        source: str = "manual",
        source_reference: Optional[str] = None,
        confidence: str = "medium",
        first_seen: Optional[datetime] = None,
        expiration_date: Optional[datetime] = None,
        tags: Optional[list[str]] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> SecurityIoC:
        """Ingest an indicator of compromise."""
        # Validate and normalize IoC
        normalized_value = self._normalize_ioc_value(ioc_type, value)
        if not normalized_value:
            raise ConflictError(f"Invalid IoC value for type {ioc_type}")

        # Check for existing IoC
        existing = self.session.execute(
            select(SecurityIoC).where(
                and_(
                    SecurityIoC.project_id == project_id,
                    SecurityIoC.ioc_type == ioc_type,
                    SecurityIoC.value == normalized_value,
                )
            )
        ).scalar_one_or_none()

        if existing:
            # Update existing IoC
            existing.last_seen = datetime.now(timezone.utc)
            existing.confidence = confidence
            existing.is_active = True
            if description:
                existing.description = description
            if tags:
                existing.tags_json = tags
            if metadata:
                existing.metadata_json = metadata
            self.session.commit()
            return existing

        # Create new IoC
        ioc = SecurityIoC(
            id=str(uuid.uuid4()),
            project_id=project_id,
            ioc_type=ioc_type,
            value=normalized_value,
            description=description,
            source=source,
            source_reference=source_reference,
            confidence=confidence,
            first_seen=first_seen or datetime.now(timezone.utc),
            last_seen=datetime.now(timezone.utc),
            expiration_date=expiration_date,
            tags_json=tags or [],
            metadata_json=metadata,
            is_active=True,
        )

        self.session.add(ioc)
        self.session.flush()

        self._record_audit(
            project_id=project_id,
            event_type="ioc_ingested",
            actor="system",
            details={"ioc_type": ioc_type, "value": normalized_value},
        )

        self.session.commit()
        return ioc

    def _normalize_ioc_value(self, ioc_type: str, value: str) -> Optional[str]:
        """Normalize IoC value based on type."""
        value = value.strip().lower()

        if ioc_type == "ip_address":
            # Basic IP validation
            if re.match(r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$', value):
                return value
            return None

        elif ioc_type == "domain":
            # Basic domain validation
            if re.match(r'^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*\.[a-z]{2,}$', value):
                return value
            return None

        elif ioc_type == "url":
            # Basic URL validation
            if value.startswith(('http://', 'https://')):
                return value
            return None

        elif ioc_type == "file_hash":
            # SHA256 hash validation
            if re.match(r'^[a-f0-9]{64}$', value):
                return value
            return None

        elif ioc_type == "email":
            # Basic email validation
            if re.match(r'^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$', value):
                return value
            return None

        elif ioc_type == "cve_id":
            # CVE ID validation
            if re.match(r'^CVE-\d{4}-\d{4,}$', value.upper()):
                return value.upper()
            return None

        else:
            # For other types, just return the value
            return value if value else None

    def list_iocs(
        self,
        project_id: str,
        ioc_type: Optional[str] = None,
        confidence: Optional[str] = None,
        is_active: Optional[bool] = None,
        limit: int = 100,
    ) -> list[SecurityIoC]:
        """List IoCs with filters."""
        query = select(SecurityIoC).where(SecurityIoC.project_id == project_id)

        if ioc_type:
            query = query.where(SecurityIoC.ioc_type == ioc_type)
        if confidence:
            query = query.where(SecurityIoC.confidence == confidence)
        if is_active is not None:
            query = query.where(SecurityIoC.is_active == is_active)

        return list(
            self.session.execute(
                query.order_by(SecurityIoC.created_at.desc()).limit(limit)
            ).scalars().all()
        )

    def deactivate_ioc(self, ioc_id: str, project_id: str) -> SecurityIoC:
        """Deactivate an IoC."""
        ioc = self.session.execute(
            select(SecurityIoC).where(
                and_(
                    SecurityIoC.id == ioc_id,
                    SecurityIoC.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not ioc:
            raise NotFoundError(f"IoC {ioc_id} not found")

        ioc.is_active = False
        ioc.updated_at = datetime.now(timezone.utc)

        self._record_audit(
            project_id=project_id,
            event_type="ioc_deactivated",
            actor="system",
            details={"ioc_id": ioc_id},
        )

        self.session.commit()
        return ioc

    # ── Threat Hunting ─────────────────────────────────────────────────────

    def create_hunt(
        self,
        project_id: str,
        name: str,
        hunt_type: str,
        description: Optional[str] = None,
        hypothesis: Optional[str] = None,
        scope: Optional[dict[str, Any]] = None,
        queries: Optional[list[dict[str, Any]]] = None,
        created_by: str = "system",
    ) -> SecurityThreatHunt:
        """Create a new threat hunting session."""
        hunt = SecurityThreatHunt(
            id=str(uuid.uuid4()),
            project_id=project_id,
            name=name,
            description=description,
            hunt_type=hunt_type,
            status="planned",
            hypothesis=hypothesis,
            scope_json=scope,
            queries_json=queries or [],
            findings_json=[],
            confidence="low",
            created_by=created_by,
        )

        self.session.add(hunt)
        self.session.flush()

        self._record_audit(
            project_id=project_id,
            event_type="threat_hunt_created",
            actor=created_by,
            details={"hunt_type": hunt_type, "name": name},
        )

        self.session.commit()
        return hunt

    def get_hunt(self, hunt_id: str, project_id: str) -> SecurityThreatHunt:
        """Get a threat hunt by ID."""
        hunt = self.session.execute(
            select(SecurityThreatHunt).where(
                and_(
                    SecurityThreatHunt.id == hunt_id,
                    SecurityThreatHunt.project_id == project_id,
                )
            )
        ).scalar_one_or_none()

        if not hunt:
            raise NotFoundError(f"Threat hunt {hunt_id} not found")
        return hunt

    def list_hunts(
        self,
        project_id: str,
        hunt_type: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
    ) -> list[SecurityThreatHunt]:
        """List threat hunts with filters."""
        query = select(SecurityThreatHunt).where(SecurityThreatHunt.project_id == project_id)

        if hunt_type:
            query = query.where(SecurityThreatHunt.hunt_type == hunt_type)
        if status:
            query = query.where(SecurityThreatHunt.status == status)

        return list(
            self.session.execute(
                query.order_by(SecurityThreatHunt.created_at.desc()).limit(limit)
            ).scalars().all()
        )

    def execute_hunt(self, hunt_id: str, project_id: str) -> SecurityThreatHunt:
        """Execute a threat hunting session."""
        hunt = self.get_hunt(hunt_id, project_id)

        if hunt.status not in ("planned", "paused"):
            raise ConflictError(f"Cannot execute hunt in status {hunt.status}")

        hunt.status = "active"
        hunt.started_at = datetime.now(timezone.utc)
        self.session.commit()

        # Execute based on hunt type
        findings = self._execute_hunt_queries(hunt)

        hunt.findings_json = findings
        hunt.status = "completed"
        hunt.completed_at = datetime.now(timezone.utc)
        hunt.confidence = self._calculate_hunt_confidence(findings)

        self._record_audit(
            project_id=project_id,
            event_type="threat_hunt_completed",
            actor="system",
            details={"hunt_id": hunt_id, "findings_count": len(findings)},
        )

        self.session.commit()
        return hunt

    def _execute_hunt_queries(self, hunt: SecurityThreatHunt) -> list[dict[str, Any]]:
        """Execute hunt queries and return findings."""
        findings = []

        # For each query in the hunt
        for query in hunt.queries_json:
            query_type = query.get("type", "ioc_search")
            query_params = query.get("params", {})

            if query_type == "ioc_search":
                # Search for IoCs in assets
                ioc_findings = self._search_iocs_in_assets(hunt.project_id, query_params)
                findings.extend(ioc_findings)

            elif query_type == "vulnerability_correlation":
                # Correlate vulnerabilities with assets
                vuln_findings = self._correlate_vulnerabilities(hunt.project_id, query_params)
                findings.extend(vuln_findings)

            elif query_type == "anomaly_detection":
                # Detect anomalies in asset behavior
                anomaly_findings = self._detect_anomalies(hunt.project_id, query_params)
                findings.extend(anomaly_findings)

        return findings

    def _search_iocs_in_assets(self, project_id: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        """Search for IoCs in asset inventory."""
        findings = []

        # Get all active IoCs
        iocs = self.session.execute(
            select(SecurityIoC).where(
                and_(
                    SecurityIoC.project_id == project_id,
                    SecurityIoC.is_active == True,
                )
            )
        ).scalars().all()

        # Get all assets
        assets = self.session.execute(
            select(SecurityInventoryAsset).where(
                SecurityInventoryAsset.project_id == project_id
            )
        ).scalars().all()

        # Check for matches
        for ioc in iocs:
            for asset in assets:
                # Check if IoC value appears in asset attributes
                asset_data = {
                    "hostname": getattr(asset, "hostname", ""),
                    "ip_address": getattr(asset, "ip_address", ""),
                    "domain": getattr(asset, "domain", ""),
                    "url": getattr(asset, "url", ""),
                }

                for field, value in asset_data.items():
                    if value and ioc.value.lower() in str(value).lower():
                        findings.append({
                            "type": "ioc_match",
                            "ioc_id": ioc.id,
                            "ioc_type": ioc.ioc_type,
                            "ioc_value": ioc.value,
                            "asset_id": asset.id,
                            "asset_field": field,
                            "confidence": ioc.confidence,
                            "description": f"IoC {ioc.value} found in asset {asset.id} field {field}",
                        })

        return findings

    def _correlate_vulnerabilities(self, project_id: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        """Correlate vulnerabilities with assets."""
        findings = []

        # Get open findings
        findings_db = self.session.execute(
            select(SecurityFinding).where(
                and_(
                    SecurityFinding.project_id == project_id,
                    SecurityFinding.status == "open",
                )
            )
        ).scalars().all()

        for finding in findings_db:
            findings.append({
                "type": "vulnerability",
                "finding_id": finding.id,
                "cve_id": finding.cve_id,
                "severity": finding.severity,
                "confidence": finding.confidence,
                "state": finding.state,
                "asset_id": finding.asset_id,
                "description": f"Open vulnerability {finding.cve_id} on asset {finding.asset_id}",
            })

        return findings

    def _detect_anomalies(self, project_id: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        """Detect anomalies in asset behavior."""
        findings = []

        # Get assets with recent changes
        assets = self.session.execute(
            select(SecurityInventoryAsset).where(
                SecurityInventoryAsset.project_id == project_id
            )
        ).scalars().all()

        # Look for unusual patterns
        for asset in assets:
            # Check for new assets (created recently)
            if hasattr(asset, "created_at"):
                created_at = asset.created_at
                if created_at and (datetime.now(timezone.utc) - created_at).days < 7:
                    findings.append({
                        "type": "new_asset",
                        "asset_id": asset.id,
                        "created_at": created_at.isoformat(),
                        "description": f"New asset discovered: {asset.id}",
                        "confidence": "medium",
                    })

        return findings

    def _calculate_hunt_confidence(self, findings: list[dict[str, Any]]) -> str:
        """Calculate confidence based on findings."""
        if not findings:
            return "low"

        # Count high-confidence findings
        high_conf = sum(1 for f in findings if f.get("confidence") == "high")
        medium_conf = sum(1 for f in findings if f.get("confidence") == "medium")

        if high_conf > 0:
            return "high"
        elif medium_conf > 0 or len(findings) > 5:
            return "medium"
        else:
            return "low"

    def _record_audit(
        self,
        project_id: str,
        event_type: str,
        actor: str,
        details: Optional[dict[str, Any]] = None,
    ) -> SecurityAuditEvent:
        """Record an audit event."""
        event = SecurityAuditEvent(
            id=str(uuid.uuid4()),
            project_id=project_id,
            event_type=event_type,
            actor=actor,
            assessment_id=None,
            scope_id=None,
            details_json=details or {},
        )
        self.session.add(event)
        return event

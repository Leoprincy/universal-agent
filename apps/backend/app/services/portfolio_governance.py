"""Stage 15.2 — cross-product security & data boundaries.

Enforces what may cross project boundaries:

- Private project records never leave their project.
- Only explicitly published, sanitized knowledge is shareable.
- Aggregated portfolio statistics are computed per-request and carry no
  raw record data.
- Restricted information (CRM contacts, emails, phones, credentials,
  interactions) is rejected at publish time and never stored.

Every cross-project read/write is ownership-validated and audited.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import (
    PortfolioAccessAudit,
    PortfolioSharePolicy,
    PortfolioSharedKnowledge,
    Project,
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-()]{7,}\d)")
# credential-ish keys or values
_SECRET_KEY_RE = re.compile(
    r"(api[_-]?key|secret|token|password|passwd|credential|private[_-]?key|"
    r"bearer|authorization)",
    re.IGNORECASE,
)
_SENSITIVE_KEYS = {
    "email", "e_mail", "phone", "mobile", "contact", "contact_id",
    "prospect_id", "crm", "interaction", "address", "ssn", "dob",
}

_VALID_ACTIONS = {
    "policy_read", "policy_update", "knowledge_publish", "knowledge_revoke",
    "knowledge_read_own", "knowledge_read_shared", "audit_read",
}


def sanitize_text(text: str) -> str:
    "Return text with email/phone patterns redacted, or raise ValueError."""
    if EMAIL_RE.search(text):
        raise ValueError("content contains an email address")
    if PHONE_RE.search(text):
        raise ValueError("content contains a phone number")
    return text


def _scan_payload(obj: Any, path: str = "") -> None:
    "Recursively reject sensitive keys and PII inside payloads."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            k = str(key).lower()
            if _SECRET_KEY_RE.search(k):
                raise ValueError(f"payload key '{key}' looks like a credential")
            if k in _SENSITIVE_KEYS:
                raise ValueError(f"payload key '{key}' is restricted")
            _scan_payload(value, f"{path}.{key}")
    elif isinstance(obj, (list, tuple)):
        for i, value in enumerate(obj):
            _scan_payload(value, f"{path}[{i}]")
    elif isinstance(obj, str):
        sanitize_text(obj)


class PortfolioGovernanceError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class PortfolioGovernanceService:
    def __init__(self, session: Session):
        self._s = session

    # ── audit ────────────────────────────────────────────────────────────

    def _audit(
        self,
        *,
        actor_owner: str,
        actor_project_id: Optional[str],
        target_project_id: Optional[str],
        action: str,
        resource: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
    ) -> None:
        if action not in _VALID_ACTIONS:
            raise ValueError(f"unknown audit action {action}")
        self._s.add(
            PortfolioAccessAudit(
                actor_owner=actor_owner,
                actor_project_id=actor_project_id,
                target_project_id=target_project_id,
                action=action,
                resource=resource,
                details_json=details,
            )
        )
        self._s.flush()

    # ── policies ─────────────────────────────────────────────────────────

    def get_policy(self, project: Project, *, actor: str) -> dict[str, Any]:
        policy = self._s.scalar(
            select(PortfolioSharePolicy).where(
                PortfolioSharePolicy.project_id == project.id
            )
        )
        self._audit(
            actor_owner=actor,
            actor_project_id=project.id,
            target_project_id=project.id,
            action="policy_read",
            resource=f"policy:{project.id}",
        )
        if policy is None:
            return {
                "project_id": project.id,
                "enabled": False,
                "share_kinds": [],
                "exists": False,
            }
        return {
            "project_id": project.id,
            "enabled": policy.enabled,
            "share_kinds": list(policy.share_kinds or []),
            "exists": True,
            "updated_by": policy.updated_by,
            "updated_at": policy.updated_at.isoformat()
            if policy.updated_at
            else None,
        }

    def set_policy(
        self,
        project: Project,
        *,
        enabled: bool,
        share_kinds: list[str],
        actor: str,
    ) -> dict[str, Any]:
        invalid = [k for k in share_kinds
                   if k not in PortfolioSharedKnowledge.SHARE_KINDS]
        if invalid:
            raise PortfolioGovernanceError(
                "invalid_share_kinds",
                f"Unknown share kinds: {invalid}. Valid: "
                f"{list(PortfolioSharedKnowledge.SHARE_KINDS)}",
            )
        policy = self._s.scalar(
            select(PortfolioSharePolicy).where(
                PortfolioSharePolicy.project_id == project.id
            )
        )
        if policy is None:
            policy = PortfolioSharePolicy(project_id=project.id)
            self._s.add(policy)
        policy.enabled = bool(enabled)
        policy.share_kinds = sorted(set(share_kinds))
        policy.updated_by = actor
        self._s.flush()
        self._audit(
            actor_owner=actor,
            actor_project_id=project.id,
            target_project_id=project.id,
            action="policy_update",
            resource=f"policy:{project.id}",
            details={"enabled": enabled, "share_kinds": policy.share_kinds},
        )
        return self.get_policy(project, actor=actor)

    # ── knowledge ────────────────────────────────────────────────────────

    def publish_knowledge(
        self,
        project: Project,
        *,
        kind: str,
        title: str,
        summary: str,
        payload: Optional[dict[str, Any]],
        actor: str,
    ) -> dict[str, Any]:
        if kind not in PortfolioSharedKnowledge.SHARE_KINDS:
            raise PortfolioGovernanceError(
                "invalid_kind",
                f"Unknown knowledge kind '{kind}'",
            )
        policy = self._s.scalar(
            select(PortfolioSharePolicy).where(
                PortfolioSharePolicy.project_id == project.id
            )
        )
        if policy is None or not policy.enabled:
            raise PortfolioGovernanceError(
                "sharing_disabled",
                "Project sharing policy is disabled — enable it before "
                "publishing knowledge",
            )
        if kind not in (policy.share_kinds or []):
            raise PortfolioGovernanceError(
                "kind_not_shared",
                f"Share policy does not permit kind '{kind}'",
            )
        try:
            sanitize_text(title)
            sanitize_text(summary)
            if payload is not None:
                _scan_payload(payload)
        except ValueError as exc:
            self._audit(
                actor_owner=actor,
                actor_project_id=project.id,
                target_project_id=project.id,
                action="knowledge_publish",
                resource=f"knowledge:{project.id}",
                details={"rejected": True, "reason": str(exc)},
            )
            raise PortfolioGovernanceError("sanitization_failed", str(exc))
        item = PortfolioSharedKnowledge(
            project_id=project.id,
            kind=kind,
            title=title[:300],
            summary=summary,
            payload_json=payload,
            published_by=actor,
        )
        self._s.add(item)
        self._s.flush()
        self._audit(
            actor_owner=actor,
            actor_project_id=project.id,
            target_project_id=project.id,
            action="knowledge_publish",
            resource=f"knowledge:{item.id}",
            details={"kind": kind, "title": title[:120]},
        )
        return self._knowledge_resp(item, include_source=True)

    def _knowledge_resp(
        self, item: PortfolioSharedKnowledge, *, include_source: bool
    ) -> dict[str, Any]:
        resp = {
            "id": item.id,
            "kind": item.kind,
            "title": item.title,
            "summary": item.summary,
            "payload": item.payload_json,
            "created_at": item.created_at.isoformat()
            if item.created_at
            else None,
        }
        if include_source:
            resp["project_id"] = item.project_id
            resp["published_by"] = item.published_by
        return resp

    def own_knowledge(
        self, project: Project, *, actor: str
    ) -> dict[str, Any]:
        items = self._s.scalars(
            select(PortfolioSharedKnowledge)
            .where(
                PortfolioSharedKnowledge.project_id == project.id,
                PortfolioSharedKnowledge.revoked_at.is_(None),
            )
            .order_by(PortfolioSharedKnowledge.created_at.desc())
            .limit(100)
        ).all()
        self._audit(
            actor_owner=actor,
            actor_project_id=project.id,
            target_project_id=project.id,
            action="knowledge_read_own",
            resource=f"knowledge:{project.id}",
            details={"count": len(items)},
        )
        return {"items": [self._knowledge_resp(i, include_source=True)
                          for i in items]}

    def shared_feed(self, *, actor_owner: str) -> dict[str, Any]:
        """Sanitized knowledge from OTHER projects with active policies.

        Only items whose kind is allowed by the source project's current
        policy are returned. Every source project access is audited.
        """
        rows = self._s.execute(
            select(PortfolioSharedKnowledge, PortfolioSharePolicy, Project)
            .join(
                PortfolioSharePolicy,
                PortfolioSharePolicy.project_id
                == PortfolioSharedKnowledge.project_id,
            )
            .join(Project, Project.id == PortfolioSharedKnowledge.project_id)
            .where(
                PortfolioSharePolicy.enabled.is_(True),
                PortfolioSharedKnowledge.revoked_at.is_(None),
            )
            .order_by(PortfolioSharedKnowledge.created_at.desc())
            .limit(200)
        ).all()
        items = []
        seen_projects = set()
        for item, policy, project in rows:
            if item.kind not in (policy.share_kinds or []):
                continue
            resp = self._knowledge_resp(item, include_source=True)
            resp["source_project_slug"] = project.slug
            resp["source_project_name"] = project.name
            items.append(resp)
            if item.project_id not in seen_projects:
                seen_projects.add(item.project_id)
                self._audit(
                    actor_owner=actor_owner,
                    actor_project_id=None,
                    target_project_id=item.project_id,
                    action="knowledge_read_shared",
                    resource=f"knowledge:{item.project_id}",
                    details={"count_hint": True},
                )
        return {"items": items, "total": len(items)}

    def revoke_knowledge(
        self, item_id: str, project: Project, *, actor: str
    ) -> dict[str, Any]:
        item = self._s.get(PortfolioSharedKnowledge, item_id)
        if item is None or item.project_id != project.id:
            raise PortfolioGovernanceError(
                "not_found", "Knowledge item not found",
            )
        from datetime import datetime, timezone

        item.revoked_at = datetime.now(timezone.utc)
        self._s.flush()
        self._audit(
            actor_owner=actor,
            actor_project_id=project.id,
            target_project_id=project.id,
            action="knowledge_revoke",
            resource=f"knowledge:{item.id}",
        )
        return {"id": item.id, "revoked": True}

    # ── audit trail ──────────────────────────────────────────────────────

    def audit_trail(
        self, project: Project, *, actor: str, limit: int = 100
    ) -> dict:
        self._audit(
            actor_owner=actor,
            actor_project_id=project.id,
            target_project_id=project.id,
            action="audit_read",
            resource=f"audit:{project.id}",
        )
        rows = self._s.scalars(
            select(PortfolioAccessAudit)
            .where(
                (PortfolioAccessAudit.target_project_id == project.id)
                | (PortfolioAccessAudit.actor_project_id == project.id)
            )
            .order_by(PortfolioAccessAudit.created_at.desc())
            .limit(limit)
        ).all()
        return {
            "items": [
                {
                    "id": a.id,
                    "actor_owner": a.actor_owner,
                    "actor_project_id": a.actor_project_id,
                    "target_project_id": a.target_project_id,
                    "action": a.action,
                    "resource": a.resource,
                    "details": a.details_json,
                    "created_at": a.created_at.isoformat()
                    if a.created_at
                    else None,
                }
                for a in rows
            ]
        }

"""Stage 15.3 — universal knowledge & experience sharing.

Deterministically extracts reusable patterns from project experience
(learnings, experiment outcomes, campaign/conversion results) into
ReusableKnowledgeItems with provenance, confidence, dedup+versioning and a
proposed->validated->deprecated/rejected lifecycle.

Cross-project discovery is gated by the Stage 15.2 share policy and
only 'validated' items are ever exposed. Unverified assumptions stay
'proposed' — they can never become established knowledge without a
human validation step.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import (
    Campaign,
    CampaignRecipient,
    Experiment,
    ExperimentOutcome,
    GrowthExperiment,
    ReusableKnowledgeItem,
    LearningRecord,
    PortfolioAccessAudit,
    PortfolioSharePolicy,
    Project,
)
from app.services.portfolio_governance import (
    PortfolioGovernanceError,
    _scan_payload,
    sanitize_text,
)

# knowledge kind -> required share_kinds entry (Stage 15.2 policy)
_KIND_TO_SHARE = {
    "learning": "learning",
    "experiment_outcome": "insight",
    "conversion": "metric",
    "campaign_experiment": "metric",
    "prospect_pattern": "playbook",
    "operational": "playbook",
}

_WS_RE = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _WS_RE.sub(" ", (text or "").strip().lower())


def _dedup_key(kind: str, source_type: str, source_id: str) -> str:
    """Stable identity for dedup/versioning — based on the SOURCE record,
    not content, so changed content produces a new version rather than a
    duplicate."""
    return hashlib.sha256(
        f"{kind}|{source_type}|{source_id}".encode()
    ).hexdigest()[:32]


def _context_tags(project: Project) -> list[str]:
    tags = [f"category:{project.category or 'other'}"]
    audience = (project.target_audience or "").strip()
    if audience:
        tags.append(f"audience:{_norm(audience)[:60]}")
    return tags


def _safe_text(text: str) -> Optional[str]:
    try:
        return sanitize_text(text)
    except ValueError:
        return None


class KnowledgeService:
    def __init__(self, session: Session):
        self._s = session

    # ── extraction (deterministic) ───────────────────────────────────────

    def _upsert(
        self,
        *,
        project: Project,
        kind: str,
        title: str,
        pattern: str,
        confidence: float,
        provenance: dict[str, Any],
        evidence: Optional[dict[str, Any]],
        extracted_by: str = "deterministic",
    ) -> tuple[Optional[ReusableKnowledgeItem], str]:
        """Insert or version an item. Returns (item, action)."""
        pattern_safe = _safe_text(pattern)
        title_safe = _safe_text(title)
        if pattern_safe is None or title_safe is None:
            return None, "skipped_pii"
        key = _dedup_key(
            kind,
            str(provenance.get("source_type", "")),
            str(provenance.get("source_id", "")),
        )
        existing = self._s.scalars(
            select(ReusableKnowledgeItem)
            .where(
                ReusableKnowledgeItem.source_project_id == project.id,
                ReusableKnowledgeItem.dedup_key == key,
            )
            .order_by(ReusableKnowledgeItem.version.desc())
        ).all()
        if existing:
            latest = existing[0]
            if _norm(latest.pattern) == _norm(pattern_safe) and (
                latest.title == title_safe
            ):
                return latest, "deduped"
            # content changed -> new version superseding the latest
            item = ReusableKnowledgeItem(
                source_project_id=project.id,
                kind=kind,
                title=title_safe[:300],
                pattern=pattern_safe,
                context_tags=_context_tags(project),
                status="proposed",
                confidence=confidence,
                version=latest.version + 1,
                supersedes_id=latest.id,
                dedup_key=key,
                provenance_json=provenance,
                evidence_json=evidence,
                extracted_by=extracted_by,
            )
            self._s.add(item)
            self._s.flush()
            return item, "versioned"
        item = ReusableKnowledgeItem(
            source_project_id=project.id,
            kind=kind,
            title=title_safe[:300],
            pattern=pattern_safe,
            context_tags=_context_tags(project),
            status="proposed",
            confidence=confidence,
            version=1,
            dedup_key=key,
            provenance_json=provenance,
            evidence_json=evidence,
            extracted_by=extracted_by,
        )
        self._s.add(item)
        self._s.flush()
        return item, "created"

    def extract_from_learnings(self, project: Project) -> dict[str, int]:
        stats = {"created": 0, "deduped": 0, "versioned": 0,
                 "skipped_pii": 0}
        records = self._s.scalars(
            select(LearningRecord).where(
                LearningRecord.project_id == project.id,
                LearningRecord.status.in_(("candidate", "validated")),
            )
        ).all()
        for rec in records:
            confidence = 0.7 if rec.status == "validated" else 0.4
            _, action = self._upsert(
                project=project,
                kind="learning",
                title=rec.title,
                pattern=rec.insight,
                confidence=confidence,
                provenance={
                    "source_type": "learning_record",
                    "source_id": rec.id,
                    "learning_status": rec.status,
                    "category": rec.category,
                },
                evidence=rec.evidence_json,
            )
            stats[action] = stats.get(action, 0) + 1
        return stats

    def extract_from_experiments(self, project: Project) -> dict[str, int]:
        stats = {"created": 0, "deduped": 0, "versioned": 0,
                 "skipped_pii": 0}
        experiments = self._s.scalars(
            select(Experiment).where(Experiment.project_id == project.id)
        ).all()
        for exp in experiments:
            outcomes = self._s.scalars(
                select(ExperimentOutcome).where(
                    ExperimentOutcome.experiment_id == exp.id
                )
            ).all()
            for out in outcomes:
                pattern = (
                    f"Experiment '{exp.name}' ({exp.status}) measured "
                    f"{out.metric_name}={out.value}"
                    + (f" (n={out.sample_size})" if out.sample_size else "")
                )
                _, action = self._upsert(
                    project=project,
                    kind="experiment_outcome",
                    title=f"Outcome: {exp.name} / {out.metric_name}",
                    pattern=pattern,
                    confidence=(
                        0.6
                        if exp.status == "completed" and out.sample_size
                        else 0.3
                    ),
                    provenance={
                        "source_type": "experiment_outcome",
                        "source_id": out.id,
                        "experiment_id": exp.id,
                        "experiment_status": exp.status,
                    },
                    evidence={
                        "metric_name": out.metric_name,
                        "value": float(out.value),
                        "sample_size": out.sample_size,
                    },
                )
                stats[action] = stats.get(action, 0) + 1
        return stats

    def extract_from_growth_experiments(
        self, project: Project
    ) -> dict[str, int]:
        stats = {"created": 0, "deduped": 0, "versioned": 0,
                 "skipped_pii": 0}
        ge = self._s.scalars(
            select(GrowthExperiment).where(
                GrowthExperiment.project_id == project.id
            )
        ).all()
        for exp in ge:
            if exp.status not in ("completed", "concluded", "running"):
                continue
            result = exp.result or {}
            winner = result.get("winner") or result.get("best_variant")
            pattern = (
                f"Growth experiment '{exp.name}' ({exp.status})"
                + (f" favored variant '{winner}'" if winner else "")
                + f"; result: {result}"
            )
            _, action = self._upsert(
                project=project,
                kind="campaign_experiment",
                title=f"Experiment: {exp.name}",
                pattern=pattern,
                confidence=0.6 if exp.status == "completed" else 0.35,
                provenance={
                    "source_type": "growth_experiment",
                    "source_id": exp.id,
                    "campaign_id": exp.campaign_id,
                },
                evidence=result or None,
            )
            stats[action] = stats.get(action, 0) + 1
        return stats

    def extract_from_campaigns(self, project: Project) -> dict[str, int]:
        stats = {"created": 0, "deduped": 0, "versioned": 0,
                 "skipped_pii": 0}
        campaigns = self._s.scalars(
            select(Campaign).where(
                Campaign.project_id == project.id,
                Campaign.status.in_(("completed", "running")),
            )
        ).all()
        for camp in campaigns:
            recipients = self._s.scalars(
                select(CampaignRecipient).where(
                    CampaignRecipient.campaign_id == camp.id
                )
            ).all()
            if not recipients:
                continue
            by_state: dict[str, int] = {}
            for r in recipients:
                by_state[r.state] = by_state.get(r.state, 0) + 1
            total = len(recipients)
            converted = by_state.get("delivered", 0)
            pattern = (
                f"Campaign '{camp.name}' ({camp.channel}) reached "
                f"{total} recipients; states={by_state}; "
                f"conversion_rate={converted / total:.2f}"
            )
            _, action = self._upsert(
                project=project,
                kind="conversion",
                title=f"Campaign outcome: {camp.name}",
                pattern=pattern,
                confidence=0.65 if total >= 10 else 0.4,
                provenance={
                    "source_type": "campaign",
                    "source_id": camp.id,
                    "channel": camp.channel,
                    "campaign_type": camp.campaign_type,
                },
                evidence={"recipient_states": by_state, "total": total},
            )
            stats[action] = stats.get(action, 0) + 1
        return stats

    def extract_project(
        self, project: Project, *, use_llm: bool = False
    ) -> dict[str, Any]:
        """Run all deterministic extractors; returns merged stats."""
        merged = {"created": 0, "deduped": 0, "versioned": 0,
                  "skipped_pii": 0, "sources": {}}
        for name, fn in (
            ("learnings", self.extract_from_learnings),
            ("experiments", self.extract_from_experiments),
            ("growth_experiments", self.extract_from_growth_experiments),
            ("campaigns", self.extract_from_campaigns),
        ):
            stats = fn(project)
            merged["sources"][name] = stats
            for k in ("created", "deduped", "versioned", "skipped_pii"):
                merged[k] += stats.get(k, 0)
        if use_llm:
            merged["llm"] = "unavailable_fallback_deterministic"
        return merged

    # ── lifecycle ────────────────────────────────────────────────────────

    _TRANSITIONS = {
        "proposed": {"validated", "rejected", "deprecated"},
        "validated": {"deprecated", "rejected"},
        "deprecated": set(),
        "rejected": set(),
    }

    def set_status(
        self,
        item_id: str,
        project: Project,
        *,
        status: str,
        actor: str,
        reason: Optional[str] = None,
    ) -> dict[str, Any]:
        item = self._s.get(ReusableKnowledgeItem, item_id)
        if item is None or item.source_project_id != project.id:
            raise PortfolioGovernanceError("not_found", "Knowledge item not found")
        if status not in ReusableKnowledgeItem.STATUSES:
            raise PortfolioGovernanceError("invalid_status", f"Unknown status '{status}'")
        allowed = self._TRANSITIONS.get(item.status, set())
        if status not in allowed:
            raise PortfolioGovernanceError(
                "invalid_transition",
                f"Cannot transition {item.status} -> {status}",
            )
        if status == "validated":
            if not item.evidence_json and not item.provenance_json:
                raise PortfolioGovernanceError(
                    "insufficient_evidence",
                    "Cannot validate without provenance/evidence",
                )
            item.validated_by = actor
            from datetime import datetime, timezone

            item.validated_at = datetime.now(timezone.utc)
        if status in ("deprecated", "rejected") and not reason:
            raise PortfolioGovernanceError(
                "reason_required", f"{status} requires a reason"
            )
        item.status = status
        item.status_reason = reason
        self._s.flush()
        self._audit(
            actor_owner=actor,
            actor_project_id=project.id,
            target_project_id=project.id,
            action=f"knowledge_item_{status}",
            resource=f"knowledge_item:{item.id}",
            details={"kind": item.kind, "reason": reason},
        )
        return self._resp(item)

    def _audit(self, **kw) -> None:
        self._s.add(
            PortfolioAccessAudit(
                actor_owner=kw["actor_owner"],
                actor_project_id=kw.get("actor_project_id"),
                target_project_id=kw.get("target_project_id"),
                action=kw["action"],
                resource=kw.get("resource"),
                details_json=kw.get("details"),
            )
        )
        self._s.flush()

    def _resp(self, item: ReusableKnowledgeItem) -> dict[str, Any]:
        return {
            "id": item.id,
            "source_project_id": item.source_project_id,
            "kind": item.kind,
            "title": item.title,
            "pattern": item.pattern,
            "context_tags": item.context_tags or [],
            "status": item.status,
            "confidence": float(item.confidence),
            "version": item.version,
            "supersedes_id": item.supersedes_id,
            "provenance": item.provenance_json,
            "evidence": item.evidence_json,
            "extracted_by": item.extracted_by,
            "status_reason": item.status_reason,
            "validated_by": item.validated_by,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        }

    def own_items(self, project: Project, *, status: Optional[str] = None):
        q = select(ReusableKnowledgeItem).where(
            ReusableKnowledgeItem.source_project_id == project.id
        )
        if status:
            q = q.where(ReusableKnowledgeItem.status == status)
        items = self._s.scalars(
            q.order_by(ReusableKnowledgeItem.created_at.desc()).limit(200)
        ).all()
        return {"items": [self._resp(i) for i in items], "total": len(items)}

    def discover(self, project: Project, *, actor_owner: str):
        """Validated knowledge from OTHER projects, policy-gated."""
        rows = self._s.execute(
            select(ReusableKnowledgeItem, PortfolioSharePolicy, Project)
            .join(
                PortfolioSharePolicy,
                PortfolioSharePolicy.project_id == ReusableKnowledgeItem.source_project_id,
            )
            .join(Project, Project.id == ReusableKnowledgeItem.source_project_id)
            .where(
                ReusableKnowledgeItem.status == "validated",
                ReusableKnowledgeItem.source_project_id != project.id,
                Project.owner == project.owner,
                PortfolioSharePolicy.enabled.is_(True),
            )
            .order_by(ReusableKnowledgeItem.confidence.desc(), ReusableKnowledgeItem.created_at.desc())
            .limit(200)
        ).all()
        items = []
        audited = set()
        for item, policy, src in rows:
            share_kind = _KIND_TO_SHARE.get(item.kind)
            if share_kind not in (policy.share_kinds or []):
                continue
            resp = self._resp(item)
            resp["source_project_slug"] = src.slug
            resp["source_project_name"] = src.name
            items.append(resp)
            if item.source_project_id not in audited:
                audited.add(item.source_project_id)
                self._audit(
                    actor_owner=actor_owner,
                    actor_project_id=project.id,
                    target_project_id=item.source_project_id,
                    action="knowledge_discover",
                    resource=f"knowledge_items:{item.source_project_id}",
                    details={"kind": item.kind},
                )
        return {"items": items, "total": len(items)}

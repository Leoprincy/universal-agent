"""Stage 15.4 — cross-product pattern recognition.

Deterministically clusters validated ReusableKnowledgeItems across
projects into PortfolioPatterns. Requires >=2 distinct source projects.
Re-analysis updates confidence/evidence in place via signature dedup —
no duplicate findings. Scope is honestly labeled universal /
industry_specific / project_specific / unverified.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import (
    PortfolioAccessAudit,
    PortfolioPattern,
    Project,
    ReusableKnowledgeItem,
)
from app.services.portfolio_governance import PortfolioGovernanceError

_STOP = {
    "the", "a", "an", "and", "or", "of", "to", "in", "for", "on", "is",
    "are", "was", "were", "be", "been", "by", "with", "that", "this",
    "it", "its", "as", "at", "from", "but", "not", "no", "than", "then",
}
_KIND_TO_TYPE = {
    "experiment_outcome": "repeated_success",
    "conversion": "conversion_bottleneck",
    "campaign_experiment": "acquisition_opportunity",
    "learning": "repeated_pattern",
    "prospect_pattern": "acquisition_opportunity",
    "operational": "operational_inefficiency",
}


def _tokens(text: str) -> set[str]:
    return {
        t for t in re.findall(r"[a-z0-9]{3,}", (text or "").lower())
        if t not in _STOP
    }


def _signature(kind: str, cats: list[str], tokens: set[str]) -> str:
    top = sorted(tokens)[:12]
    return hashlib.sha256(
        f"{kind}|{sorted(cats)}|{top}".encode()
    ).hexdigest()[:32]


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


class PatternService:
    def __init__(self, session: Session):
        self._s = session

    def analyze(self, owner: Optional[str] = None) -> dict[str, Any]:
        """Cluster validated knowledge items across projects."""
        from app.core.config import get_settings
        settings = get_settings()
        similarity_threshold = settings.pattern_similarity_threshold

        q = (
            select(ReusableKnowledgeItem, Project)
            .join(Project, Project.id == ReusableKnowledgeItem.source_project_id)
            .where(ReusableKnowledgeItem.status == "validated")
        )
        if owner:
            q = q.where(Project.owner == owner)
        rows = self._s.execute(q).all()

        # group items into clusters by kind + token similarity
        clusters: list[dict[str, Any]] = []
        for item, project in rows:
            toks = _tokens(f"{item.title} {item.pattern}")
            placed = False
            for cl in clusters:
                if cl["kind"] != item.kind:
                    continue
                if _jaccard(cl["tokens"], toks) >= similarity_threshold:
                    cl["items"].append((item, project))
                    cl["tokens"] |= toks
                    placed = True
                    break
            if not placed:
                clusters.append(
                    {"kind": item.kind, "tokens": set(toks),
                     "items": [(item, project)]}
                )

        stats = {"clusters": 0, "patterns_created": 0,
                 "patterns_updated": 0, "insufficient_evidence": 0,
                 "items_seen": len(rows)}
        run = self._next_run()
        for cl in clusters:
            stats["clusters"] += 1
            projects = {p.id: p for _, p in cl["items"]}
            if len(projects) < 2:
                stats["insufficient_evidence"] += 1
                continue
            cats = sorted({p.category or "other" for p in projects.values()})
            sig = _signature(cl["kind"], cats, cl["tokens"])
            ptype = _KIND_TO_TYPE.get(cl["kind"], "repeated_pattern")
            n_items = len(cl["items"])
            n_proj = len(projects)
            confidence = round(min(0.9, 0.3 + 0.15 * n_proj + 0.04 * n_items), 2)
            scope = (
                "universal" if len(set(cats)) > 1 else "industry_specific"
            )
            limitations = []
            if n_proj < 3:
                limitations.append("only 2 source projects")
            if len(set(cats)) > 1:
                limitations.append("cross-category transfer unproven")
            audiences = {
                (p.target_audience or "").strip() for p in projects.values()
            }
            if len(audiences) > 1:
                limitations.append("audience segments differ")
            evidence = {
                "item_ids": [i.id for i, _ in cl["items"]],
                "project_ids": sorted(projects),
                "categories": cats,
                "item_count": n_items,
            }
            applicability = {
                "conditions": [
                    "applies to projects with similar category/audience",
                    "requires validated knowledge evidence",
                ],
                "limitations": limitations,
                "min_projects": 2,
            }
            title = f"{ptype.replace('_', ' ').title()}: {cl['kind']} across {n_proj} projects"
            desc = (
                f"{n_items} validated knowledge items of kind "
                f"'{cl['kind']}' recur across {n_proj} projects "
                f"({', '.join(cats)})."
            )
            existing = self._s.scalar(
                select(PortfolioPattern).where(
                    PortfolioPattern.signature == sig
                )
            )
            if existing is None:
                self._s.add(
                    PortfolioPattern(
                        pattern_type=ptype, title=title[:300],
                        description=desc, signature=sig,
                        status="proposed", confidence=confidence,
                        scope=scope, applicability_json=applicability,
                        evidence_json=evidence,
                        project_ids=sorted(projects),
                        item_ids=evidence["item_ids"],
                        analysis_run=run,
                    )
                )
                stats["patterns_created"] += 1
            else:
                # incremental update — never duplicate, never downgrade
                # a human-validated status
                existing.confidence = max(
                    float(existing.confidence), confidence
                )
                existing.evidence_json = evidence
                existing.applicability_json = applicability
                existing.item_ids = evidence["item_ids"]
                existing.project_ids = sorted(projects)
                existing.analysis_run = run
                if existing.status == "proposed":
                    existing.scope = scope
                stats["patterns_updated"] += 1
        self._s.flush()
        stats["analysis_run"] = run
        return stats

    def _next_run(self) -> int:
        row = self._s.scalar(
            select(PortfolioPattern.analysis_run)
            .order_by(PortfolioPattern.analysis_run.desc())
            .limit(1)
        )
        return (row or 0) + 1

    def list_patterns(self, owner: Optional[str] = None):
        q = select(PortfolioPattern).order_by(
            PortfolioPattern.confidence.desc(),
            PortfolioPattern.created_at.desc(),
        )
        items = self._s.scalars(q.limit(200)).all()
        return {
            "items": [self._resp(p) for p in items],
            "total": len(items),
        }

    def get_pattern(self, pattern_id: str):
        p = self._s.get(PortfolioPattern, pattern_id)
        if p is None:
            raise PortfolioGovernanceError("not_found", "Pattern not found")
        return self._resp(p)

    _TRANSITIONS = {
        "proposed": {"validated", "rejected", "deprecated"},
        "validated": {"deprecated", "rejected"},
        "deprecated": set(),
        "rejected": set(),
    }

    def set_status(self, pattern_id: str, *, status: str, actor: str,
                   reason: Optional[str] = None):
        p = self._s.get(PortfolioPattern, pattern_id)
        if p is None:
            raise PortfolioGovernanceError("not_found", "Pattern not found")
        if status not in PortfolioPattern.STATUSES:
            raise PortfolioGovernanceError("invalid_status", status)
        if status not in self._TRANSITIONS.get(p.status, set()):
            raise PortfolioGovernanceError(
                "invalid_transition", f"{p.status} -> {status}")
        if status in ("deprecated", "rejected") and not reason:
            raise PortfolioGovernanceError("reason_required", status)
        p.status = status
        if reason:
            p.applicability_json = {
                **(p.applicability_json or {}), "status_reason": reason,
            }
        self._s.flush()
        self._s.add(
            PortfolioAccessAudit(
                actor_owner=actor, actor_project_id=None,
                target_project_id=None, action=f"pattern_{status}",
                resource=f"pattern:{p.id}",
                details_json={"pattern_type": p.pattern_type,
                              "reason": reason},
            )
        )
        self._s.flush()
        return self._resp(p)

    def _resp(self, p: PortfolioPattern) -> dict[str, Any]:
        return {
            "id": p.id, "pattern_type": p.pattern_type,
            "title": p.title, "description": p.description,
            "status": p.status, "confidence": float(p.confidence),
            "scope": p.scope, "applicability": p.applicability_json,
            "evidence": p.evidence_json, "project_ids": p.project_ids,
            "item_ids": p.item_ids, "analysis_run": p.analysis_run,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        }

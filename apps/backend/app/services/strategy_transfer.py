"""Stage 15.5 — intelligent strategy transfer.

Adapts validated cross-product knowledge to a destination project.
Suitability is an explainable weighted score over business model,
category, audience, maturity, resources and constraints. A transfer is
a recommendation only — approval creates a DRAFT destination strategy
that still flows through existing Stage 7/11 gates. Expected outcomes
are always labelled estimates.
"""

from __future__ import annotations

import hashlib
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import (
    PortfolioAccessAudit,
    Project,
    ReusableKnowledgeItem,
    StrategyTransfer,
)
from app.services.portfolio import PortfolioService
from app.services.portfolio_governance import PortfolioGovernanceError
from app.core.config import get_settings


def _norm(s: Optional[str]) -> str:
    return (s or "").strip().lower()


class TransferService:
    def __init__(self, session: Session):
        self._s = session
        self._portfolio = PortfolioService(session)

    # ── similarity ───────────────────────────────────────────────────────

    def _factors(self, src: Project, dst: Project, settings=None) -> dict[str, Any]:
        if settings is None:
            settings = get_settings()
        sp = self._portfolio.project_profile(src)
        dp = self._portfolio.project_profile(dst)
        f: dict[str, Any] = {}

        sm, dm = _norm(sp["business_model"].get("value")), _norm(
            dp["business_model"].get("value"))
        if sm == "unknown" or dm == "unknown":
            f["business_model"] = {"score": 0.3, "note": "model unknown — assumed partial"}
        elif sm == dm:
            f["business_model"] = {"score": 1.0, "note": f"both {sm}"}
        else:
            f["business_model"] = {"score": 0.1, "note": f"{sm} vs {dm}"}

        sc, dc = _norm(src.category), _norm(dst.category)
        f["category"] = {
            "score": 1.0 if sc == dc else (0.5 if sc and dc else 0.3),
            "note": f"{sc or '?'} vs {dc or '?'}",
        }

        sa, da = _norm(src.target_audience or ""), _norm(dst.target_audience or "")
        if not sa or not da:
            f["audience"] = {"score": 0.3, "note": "audience missing"}
        elif sa == da:
            f["audience"] = {"score": 1.0, "note": "identical audience"}
        else:
            shared = len(set(sa.split()) & set(da.split()))
            f["audience"] = {
                "score": round(min(0.8, 0.3 + 0.1 * shared), 2),
                "note": f"'{sa[:40]}' vs '{da[:40]}'",
            }

        # maturity: presence of active loops/goals/strategies
        def maturity(p):
            prof = self._portfolio.project_profile(p)
            score = 0
            if prof["autonomous_capabilities"]["loops"]:
                score += 1
            if prof["growth_objectives"]:
                score += 1
            if prof["active_strategies"]:
                score += 1
            return min(score, 3)

        sm_, dm_ = maturity(src), maturity(dst)
        f["maturity"] = {
            "score": 1.0 if sm_ == dm_ else (0.6 if abs(sm_ - dm_) == 1 else 0.3),
            "note": f"maturity {sm_}/3 vs {dm_}/3",
        }

        # resources/constraints: sandbox integrations reduce transferability
        src_sandbox = any(
            i.get("sandbox_only") for i in sp["integrations"]
        )
        dst_sandbox = any(
            i.get("sandbox_only") for i in dp["integrations"]
        )
        f["constraints"] = {
            "score": 0.5 if src_sandbox != dst_sandbox else 0.9,
            "note": "sandbox mismatch" if src_sandbox != dst_sandbox
                    else "constraints aligned",
        }

        weights = {
            "business_model": 0.3, "category": 0.2, "audience": 0.2,
            "maturity": 0.15, "constraints": 0.15,
        }
        total = sum(f[k]["score"] * w for k, w in weights.items())
        # incompatibility gate: different category AND weak/unknown
        # business model AND dissimilar audience -> not transferable
        if (
            f["category"]["score"] < 1.0
            and f["business_model"]["score"] <= 0.3
            and f["audience"]["score"] < 0.6
        ):
            total = min(total, settings.transfer_incompatibility_cap)
            f["incompatibility"] = {
                "score": 0.0,
                "note": "category+model+audience mismatch — transfer unreliable",
            }
        return {"factors": f, "suitability": round(total, 3)}

    def _evidence(self, src: Project) -> list[dict[str, Any]]:
        rows = self._s.scalars(
            select(ReusableKnowledgeItem).where(
                ReusableKnowledgeItem.source_project_id == src.id,
                ReusableKnowledgeItem.status == "validated",
            ).order_by(ReusableKnowledgeItem.confidence.desc()).limit(5)
        ).all()
        return [
            {"id": i.id, "kind": i.kind, "title": i.title,
             "pattern": i.pattern, "confidence": float(i.confidence)}
            for i in rows
        ]

    def _recommendation(self, src: Project, dst: Project,
                        evidence: list[dict[str, Any]]) -> dict[str, Any]:
        dp = self._portfolio.project_profile(dst)
        audience = dst.target_audience or "the target audience"
        items = []
        for e in evidence[:3]:
            items.append({
                "reusable": e["pattern"],
                "adaptation": (
                    f"Reframe for {dp['product_category']} aimed at "
                    f"{audience}; original evidence: {e['title']}"
                ),
                "source_item_id": e["id"],
            })
        return {
            "kind": "strategy_transfer_draft",
            "source_project_id": src.id,
            "dest_project_id": dst.id,
            "components": items,
            "expected_outcomes": {
                "label": "ESTIMATE — not measured",
                "note": "Directional only; requires validation experiment",
            },
            "risks": [
                "audience mismatch may nullify transfer",
                "category differences may change channel effectiveness",
                "small evidence base — treat as hypothesis",
            ],
            "prerequisites": [
                "destination project has active growth loop or strategy",
                "human approval before any execution",
                "validation experiment defined before rollout",
            ],
            "success_metrics": [
                "experiment primary metric vs baseline",
                "activation/conversion delta within confidence interval",
            ],
            "validation_plan": (
                "Run a bounded Stage 11 experiment on the destination "
                "project; compare against control; only adopt if "
                "statistically meaningful."
            ),
        }

    def analyze(self, src: Project, dst: Project, *, actor: str):
        if src.id == dst.id:
            raise PortfolioGovernanceError(
                "invalid", "Source and destination must differ")
        if src.owner != dst.owner:
            raise PortfolioGovernanceError(
                "forbidden", "Cross-owner transfer not permitted")
        settings = get_settings()
        min_suitability = settings.transfer_min_suitability
        incompatibility_cap = settings.transfer_incompatibility_cap
        sim = self._factors(src, dst, settings)
        evidence = self._evidence(src)
        # dedup: same src+dst+evidence signature -> return existing
        sig = hashlib.sha256(
            f"{src.id}|{dst.id}|{','.join(sorted(e['id'] for e in evidence))}"
            .encode()
        ).hexdigest()[:32]
        existing = self._s.scalar(
            select(StrategyTransfer).where(
                StrategyTransfer.dest_project_id == dst.id,
                StrategyTransfer.source_project_id == src.id,
            )
        )
        if existing and existing.status == "proposed":
            # refresh analysis in place
            existing.suitability = sim["suitability"]
            existing.factors_json = sim["factors"]
            existing.evidence_json = evidence
            if sim["suitability"] >= min_suitability:
                existing.recommendation_json = self._recommendation(
                    src, dst, evidence)
            else:
                existing.recommendation_json = None
            self._s.flush()
            return {"transfer": self._resp(existing), "deduplicated": True}
        transfer = StrategyTransfer(
            source_project_id=src.id, dest_project_id=dst.id,
            status="proposed", suitability=sim["suitability"],
            factors_json=sim["factors"], evidence_json=evidence,
            recommendation_json=(
                self._recommendation(src, dst, evidence)
                if sim["suitability"] >= min_suitability and evidence
                else None
            ),
        )
        self._s.add(transfer)
        self._s.flush()
        self._audit(actor, dst.id, src.id, "transfer_analyze",
                    f"transfer:{transfer.id}")
        return {"transfer": self._resp(transfer), "deduplicated": False}

    _TRANSITIONS = {
        "proposed": {"approved", "rejected", "expired"},
        "approved": {"expired"},
        "rejected": set(),
        "expired": set(),
    }

    def set_status(self, transfer_id: str, dst: Project, *, status: str,
                   actor: str, reason: Optional[str] = None):
        settings = get_settings()
        min_suitability = settings.transfer_min_suitability
        t = self._s.get(StrategyTransfer, transfer_id)
        if t is None or t.dest_project_id != dst.id:
            raise PortfolioGovernanceError("not_found", "Transfer not found")
        if status not in self._TRANSITIONS.get(t.status, set()):
            raise PortfolioGovernanceError(
                "invalid_transition", f"{t.status} -> {status}")
        if status == "rejected" and not reason:
            raise PortfolioGovernanceError("reason_required", status)
        if status == "approved":
            if t.suitability < min_suitability or not t.recommendation_json:
                raise PortfolioGovernanceError(
                    "insufficient_suitability",
                    "Cannot approve a transfer without a recommendation")
            t.approved_by = actor
            from datetime import datetime, timezone
            t.approved_at = datetime.now(timezone.utc)
        t.status = status
        self._s.flush()
        self._audit(actor, dst.id, t.source_project_id,
                    f"transfer_{status}", f"transfer:{t.id}")
        return self._resp(t)

    def _audit(self, actor, actor_pid, target_pid, action, resource):
        self._s.add(PortfolioAccessAudit(
            actor_owner=actor, actor_project_id=actor_pid,
            target_project_id=target_pid, action=action,
            resource=resource))
        self._s.flush()

    def list_for_project(self, project: Project):
        rows = self._s.scalars(
            select(StrategyTransfer).where(
                (StrategyTransfer.dest_project_id == project.id)
                | (StrategyTransfer.source_project_id == project.id)
            ).order_by(StrategyTransfer.created_at.desc()).limit(100)
        ).all()
        return {"items": [self._resp(t) for t in rows],
                "total": len(rows)}

    def get(self, transfer_id: str, project: Project):
        t = self._s.get(StrategyTransfer, transfer_id)
        if t is None or project.id not in (t.dest_project_id,
                                           t.source_project_id):
            raise PortfolioGovernanceError("not_found", "Transfer not found")
        return self._resp(t)

    def _resp(self, t: StrategyTransfer) -> dict[str, Any]:
        return {
            "id": t.id, "source_project_id": t.source_project_id,
            "dest_project_id": t.dest_project_id, "status": t.status,
            "suitability": float(t.suitability),
            "factors": t.factors_json, "evidence": t.evidence_json,
            "recommendation": t.recommendation_json,
            "created_strategy_id": t.created_strategy_id,
            "approved_by": t.approved_by,
            "outcome": t.outcome_json,
            "created_at": t.created_at.isoformat() if t.created_at else None,
        }

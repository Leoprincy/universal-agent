"""Stage 15.6 — portfolio intelligence & resource optimization.

Computes a per-project performance/operational snapshot from REAL
records only (experiments, outcomes, campaigns, recipients, budget
reservations, approvals, jobs, integrations, goals) and produces
explainable, evidence-referenced resource recommendations. Never
invents revenue/ROI/costs; missing data is reported honestly.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import (
    BudgetReservation,
    Campaign,
    CampaignApproval,
    CampaignRecipient,
    Experiment,
    ExperimentOutcome,
    Job,
    Project,
)
from app.services.portfolio import PortfolioService

_ACTIVE_JOB = ("pending", "running", "retrying")
_RESERVATION_OPEN = ("reserved", "committed")


def _pct(num: int, den: int) -> Optional[float]:
    return round(num / den, 3) if den else None


class PortfolioIntelService:
    def __init__(self, session: Session):
        self._s = session
        self._pf = PortfolioService(session)

    # ── per-project snapshot ─────────────────────────────────────────────

    def _project_stats(self, p: Project) -> dict[str, Any]:
        pid = p.id
        prof = self._pf.project_profile(p)

        experiments = self._s.scalar(
            select(func.count()).select_from(Experiment).where(
                Experiment.project_id == pid)) or 0
        completed_exp = self._s.scalar(
            select(func.count()).select_from(Experiment).where(
                Experiment.project_id == pid,
                Experiment.status == "completed")) or 0
        outcomes = self._s.scalar(
            select(func.count()).select_from(ExperimentOutcome).where(
                ExperimentOutcome.project_id == pid)) or 0

        campaigns = self._s.scalars(
            select(Campaign).where(Campaign.project_id == pid)).all()
        recip_states: dict[str, int] = {}
        for c in campaigns:
            for r in self._s.scalars(
                select(CampaignRecipient.state).where(
                    CampaignRecipient.campaign_id == c.id)):
                recip_states[r] = recip_states.get(r, 0) + 1
        total_recip = sum(recip_states.values())
        delivered = recip_states.get("delivered", 0)
        failed = recip_states.get("failed", 0) + recip_states.get(
            "bounced", 0)

        approvals_pending = self._s.scalar(
            select(func.count()).select_from(CampaignApproval).where(
                CampaignApproval.project_id == pid,
                CampaignApproval.status == "pending")) or 0

        budget = self._s.scalar(
            select(func.coalesce(func.sum(BudgetReservation.amount), 0))
            .where(BudgetReservation.project_id == pid,
                   BudgetReservation.status.in_(_RESERVATION_OPEN))) or 0
        daily_budget = float(
            (p.metadata_json or {}).get("daily_budget_usd") or 0)

        jobs_active = self._s.scalar(
            select(func.count()).select_from(Job).where(
                Job.project_id == pid,
                Job.status.in_(_ACTIVE_JOB))) or 0

        goals = prof["growth_objectives"]
        goals_at_risk = sum(
            1 for g in goals
            if g.get("status") in ("active", "in_progress")
            and g.get("deadline")
            and datetime.fromisoformat(
                str(g["deadline"]).replace("Z", "+00:00"))
            < datetime.now(timezone.utc)
        )

        integrations = prof["integrations"]
        integ_unhealthy = [
            i["provider"] for i in integrations
            if not i.get("enabled", True) or i.get("status") == "error"
        ]

        return {
            "project_id": pid,
            "slug": p.slug,
            "name": p.name,
            "status": p.status,
            "business_model": prof["business_model"],
            "growth": {
                "active_goals": len(goals),
                "goals_at_risk": goals_at_risk,
                "active_loops": sum(
                    1 for l in prof["autonomous_capabilities"]["loops"]
                    if l.get("status") == "active"),
                "active_strategies": len(prof["active_strategies"]),
            },
            "experiments": {
                "total": experiments,
                "completed": completed_exp,
                "outcomes_recorded": outcomes,
            },
            "campaigns": {
                "total": len(campaigns),
                "recipients": total_recip,
                "delivered": delivered,
                "failed_or_bounced": failed,
                "delivery_rate": _pct(delivered, total_recip),
                "failure_rate": _pct(failed, total_recip),
            },
            "operations": {
                "pending_approvals": approvals_pending,
                "active_jobs": jobs_active,
                "open_budget": float(budget),
                "daily_budget": daily_budget or None,
                "budget_utilization": (
                    _pct(int(budget), int(daily_budget))
                    if daily_budget else None
                ),
                "unhealthy_integrations": integ_unhealthy,
            },
            "missing_information": prof["missing_information"],
        }

    def _attention_flags(self, s: dict[str, Any]) -> list[dict[str, Any]]:
        flags = []
        op = s["operations"]
        if op["pending_approvals"]:
            flags.append({
                "flag": "pending_approvals",
                "severity": "high",
                "detail": f"{op['pending_approvals']} approval(s) blocking",
            })
        if s["growth"]["goals_at_risk"]:
            flags.append({
                "flag": "goals_at_risk",
                "severity": "high",
                "detail": f"{s['growth']['goals_at_risk']} goal(s) past deadline",
            })
        if s["campaigns"]["failure_rate"] is not None and (
            s["campaigns"]["failure_rate"] or 0) > 0.2:
            flags.append({
                "flag": "deliverability",
                "severity": "medium",
                "detail": f"{s['campaigns']['failure_rate']:.0%} recipient failure/bounce",
            })
        if op["budget_utilization"] is not None and (
            op["budget_utilization"] or 0) > 0.8:
            flags.append({
                "flag": "budget_pressure",
                "severity": "medium",
                "detail": f"{op['budget_utilization']:.0%} of daily budget committed",
            })
        if op["unhealthy_integrations"]:
            flags.append({
                "flag": "integration_health",
                "severity": "medium",
                "detail": f"unhealthy: {', '.join(op['unhealthy_integrations'])}",
            })
        if s["growth"]["active_loops"] == 0 and s["growth"]["active_strategies"]:
            flags.append({
                "flag": "no_autonomous_loop",
                "severity": "low",
                "detail": "strategies exist but no active growth loop",
            })
        if s["experiments"]["total"] == 0 and s["growth"]["active_strategies"]:
            flags.append({
                "flag": "no_experiment_evidence",
                "severity": "low",
                "detail": "no experiments — recommendations lack evidence",
            })
        if s["status"] != "active":
            flags.append({
                "flag": "project_inactive",
                "severity": "high",
                "detail": f"project status={s['status']}",
            })
        return flags

    # ── portfolio assessment ─────────────────────────────────────────────

    def assess(self, owner: str) -> dict[str, Any]:
        projects = self._s.scalars(
            select(Project).where(Project.owner == owner)
            .order_by(Project.created_at)).all()
        rows = []
        for p in projects:
            st = self._project_stats(p)
            st["attention_flags"] = self._attention_flags(st)
            st["attention_score"] = sum(
                {"high": 3, "medium": 2, "low": 1}[f["severity"]]
                for f in st["attention_flags"])
            rows.append(st)
        rows.sort(key=lambda r: -r["attention_score"])
        return {
            "projects": rows,
            "portfolio": {
                "total_projects": len(rows),
                "needs_attention": sum(
                    1 for r in rows if r["attention_score"] > 0),
                "pending_approvals_total": sum(
                    r["operations"]["pending_approvals"] for r in rows),
                "open_budget_total": round(
                    sum(r["operations"]["open_budget"] for r in rows), 4),
                "active_jobs_total": sum(
                    r["operations"]["active_jobs"] for r in rows),
            },
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    # ── recommendations ──────────────────────────────────────────────────

    def recommend(self, owner: str) -> dict[str, Any]:
        assessment = self.assess(owner)
        recs = []
        projects = {r["slug"]: r for r in assessment["projects"]}
        rows = assessment["projects"]

        # 1) attention-ranked projects
        for r in rows:
            if r["attention_score"] == 0:
                continue
            top = sorted(r["attention_flags"],
                         key=lambda f: -{"high": 3, "medium": 2,
                                          "low": 1}[f["severity"]])
            recs.append({
                "kind": "attention",
                "project_id": r["project_id"],
                "project_slug": r["slug"],
                "priority": "high" if r["attention_score"] >= 3 else "medium",
                "action": f"Review {r['slug']}: {top[0]['detail']}",
                "rationale": [f["detail"] for f in top],
                "evidence": {
                    "attention_flags": r["attention_flags"],
                    "experiments": r["experiments"],
                    "campaigns": r["campaigns"],
                },
                "confidence": "medium" if r["experiments"]["total"] else "low",
                "alternatives": [
                    "defer if no active strategy depends on it",
                    "reduce scope to highest-severity flag only",
                ],
                "trade_offs": [
                    "attention is finite — other projects wait",
                    "acting without experiment evidence is speculative",
                ],
            })

        # 2) resource conflicts: multiple projects near budget cap
        pressured = [
            r for r in rows
            if (r["operations"]["budget_utilization"] or 0) > 0.8
        ]
        if len(pressured) > 1:
            recs.append({
                "kind": "resource_conflict",
                "project_id": None,
                "project_slug": None,
                "priority": "high",
                "action": (
                    "Budget contention: "
                    + ", ".join(r["slug"] for r in pressured)
                    + " all above 80% daily budget"
                ),
                "rationale": [
                    f"{r['slug']}: {r['operations']['budget_utilization']:.0%}"
                    for r in pressured],
                "evidence": {"projects": [
                    {"slug": r["slug"],
                     "open_budget": r["operations"]["open_budget"],
                     "daily_budget": r["operations"]["daily_budget"]}
                    for r in pressured]},
                "confidence": "high",
                "alternatives": [
                    "raise daily budget on one project (requires owner decision)",
                    "pause lowest-priority campaign until budget frees",
                    "do nothing — reservations release automatically",
                ],
                "trade_offs": [
                    "UGA does NOT move budgets autonomously",
                    "pausing delays that project's experiments",
                ],
            })

        # 3) insufficient-evidence honesty
        no_evidence = [r for r in rows
                       if r["experiments"]["total"] == 0
                       and r["growth"]["active_strategies"] > 0]
        if no_evidence:
            recs.append({
                "kind": "insufficient_evidence",
                "project_id": None,
                "project_slug": None,
                "priority": "low",
                "action": (
                    "Run baseline experiments on: "
                    + ", ".join(r["slug"] for r in no_evidence)
                    + " — recommendations there are speculative"
                ),
                "rationale": [
                    f"{r['slug']} has strategies but zero experiments"],
                "evidence": {"projects": [r["slug"] for r in no_evidence]},
                "confidence": "low",
                "alternatives": ["collect campaign/learning data first"],
                "trade_offs": ["delays optimization until data exists"],
            })

        return {
            "recommendations": recs,
            "total": len(recs),
            "assessment_summary": assessment["portfolio"],
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

"""Stage 15.1 — portfolio-wide intelligence foundation.

Computes product/project capability profiles from actual project
configuration and related records. No duplicate project registry — the
profile is derived live from existing models so it can never drift from
source data. Missing information is reported honestly as null/unknown,
never invented.
"""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import (
    GrowthLoop,
    GrowthStrategy,
    IntegrationProvider,
    Project,
    StrategyGoal,
    TargetProfile,
)

# Conservative keyword map used ONLY to label an inferred business model.
# Results are always marked source="inferred", confidence="low".
_CATEGORY_MODEL_HINTS = {
    "saas": "b2b_saas",
    "mobile_app": "consumer_mobile_app",
    "marketplace": "marketplace",
    "ecommerce": "ecommerce",
    "service": "service_business",
}
_DESCRIPTION_MODEL_HINTS = (
    ("b2b", "b2b_product"),
    ("saas", "subscription_saas"),
    ("subscription", "subscription"),
    ("marketplace", "marketplace"),
    ("freemium", "freemium"),
)

_MAX_GOALS = 20
_MAX_INTEGRATIONS = 50
_MAX_LOOPS = 20


def _meta(project: Project) -> dict[str, Any]:
    return project.metadata_json or {}


def _business_model(project: Project) -> dict[str, Any]:
    meta = _meta(project)
    for key in ("business_model", "business_model_type", "model"):
        value = meta.get(key)
        if isinstance(value, str) and value.strip():
            return {
                "value": value.strip(),
                "source": "metadata",
                "confidence": "declared",
            }
    category = (project.category or "").strip().lower()
    if category in _CATEGORY_MODEL_HINTS:
        return {
            "value": _CATEGORY_MODEL_HINTS[category],
            "source": "inferred",
            "confidence": "low",
            "basis": f"project.category='{project.category}'",
        }
    desc = (project.description or "").lower()
    for keyword, model in _DESCRIPTION_MODEL_HINTS:
        if keyword in desc:
            return {
                "value": model,
                "source": "inferred",
                "confidence": "low",
                "basis": f"keyword '{keyword}' in project.description",
            }
    return {"value": None, "source": "unknown", "confidence": "none"}


def _target_audience(session: Session, project: Project) -> dict[str, Any]:
    if project.target_audience and project.target_audience.strip():
        return {
            "value": project.target_audience.strip(),
            "source": "project.target_audience",
        }
    profile = session.scalar(
        select(TargetProfile)
        .where(TargetProfile.project_id == project.id)
        .order_by(TargetProfile.created_at.desc())
        .limit(1)
    )
    if profile and profile.target_audience:
        return {
            "value": profile.target_audience,
            "source": "target_profile",
            "profile_id": profile.id,
        }
    return {"value": None, "source": "unknown"}


def _growth_objectives(session: Session, project_id: str) -> list[dict[str, Any]]:
    goals = session.scalars(
        select(StrategyGoal)
        .where(
            StrategyGoal.project_id == project_id,
            StrategyGoal.status != "abandoned",
        )
        .order_by(StrategyGoal.created_at.desc())
        .limit(_MAX_GOALS)
    ).all()
    return [
        {
            "id": g.id,
            "name": g.name,
            "metric_name": g.metric_name,
            "metric_unit": g.metric_unit,
            "baseline_value": float(g.baseline_value),
            "current_value": float(g.current_value),
            "target_value": float(g.target_value),
            "status": g.status,
            "deadline": g.deadline.isoformat() if g.deadline else None,
        }
        for g in goals
    ]


def _integrations(session: Session, project_id: str) -> list[dict[str, Any]]:
    providers = session.scalars(
        select(IntegrationProvider)
        .where(IntegrationProvider.project_id == project_id)
        .order_by(IntegrationProvider.created_at)
        .limit(_MAX_INTEGRATIONS)
    ).all()
    return [
        {
            "id": p.id,
            "name": p.name,
            "adapter_type": p.adapter_type,
            "enabled": p.enabled,
            "sandbox_only": p.sandbox_only,
            "rate_limit_per_minute": p.rate_limit_per_minute,
        }
        for p in providers
    ]


def _autonomous_capabilities(
    session: Session, project: Project
) -> dict[str, Any]:
    loops = session.scalars(
        select(GrowthLoop)
        .where(GrowthLoop.project_id == project.id)
        .order_by(GrowthLoop.created_at)
        .limit(_MAX_LOOPS)
    ).all()
    meta = _meta(project)
    return {
        "loops": [
            {
                "id": lp.id,
                "name": lp.name,
                "mode": lp.mode,
                "status": lp.status,
                "cycle_interval_hours": lp.cycle_interval_hours,
                "cycles_run": lp.cycles_run,
                "next_cycle_at": (
                    lp.next_cycle_at.isoformat() if lp.next_cycle_at else None
                ),
            }
            for lp in loops
        ],
        "autonomy_level": meta.get("autonomy_level"),
        "execution_disabled": bool(meta.get("execution_disabled")),
        "growth_loop_disabled": bool(meta.get("growth_loop_disabled")),
    }


def _operational_constraints(
    session: Session, project: Project, integrations: list[dict[str, Any]]
) -> dict[str, Any]:
    meta = _meta(project)
    constraints: dict[str, Any] = {
        "project_status": project.status,
        "autonomy_level": meta.get("autonomy_level"),
        "execution_disabled": bool(meta.get("execution_disabled")),
    }
    sandboxed = [i["name"] for i in integrations if i["sandbox_only"]]
    if sandboxed:
        constraints["sandbox_only_integrations"] = sandboxed
    rate_limits = [
        i["rate_limit_per_minute"] for i in integrations if i["enabled"]
    ]
    if rate_limits:
        constraints["min_integration_rate_limit_per_minute"] = min(rate_limits)
    budget = meta.get("budget")
    if isinstance(budget, dict):
        constraints["budget"] = {
            k: budget[k]
            for k in ("daily_limit", "monthly_limit", "currency")
            if k in budget
        } or budget
    loops = session.scalars(
        select(GrowthLoop)
        .where(GrowthLoop.project_id == project.id)
        .limit(_MAX_LOOPS)
    ).all()
    intervals = [lp.cycle_interval_hours for lp in loops]
    if intervals:
        constraints["growth_loop_cycle_hours"] = sorted(set(intervals))
    return constraints


def _completeness(profile: dict[str, Any]) -> list[str]:
    missing: list[str] = []
    if profile["business_model"]["value"] is None:
        missing.append("business_model")
    if profile["target_audience"]["value"] is None:
        missing.append("target_audience")
    if not profile["growth_objectives"]:
        missing.append("growth_objectives")
    if not profile["integrations"]:
        missing.append("integrations")
    if not profile["autonomous_capabilities"]["loops"]:
        missing.append("autonomous_loops")
    return missing


class PortfolioService:
    """Read-only portfolio intelligence across projects."""

    def __init__(self, session: Session):
        self._session = session

    def _profile(self, project: Project) -> dict[str, Any]:
        integrations = _integrations(self._session, project.id)
        profile = {
            "project_id": project.id,
            "slug": project.slug,
            "name": project.name,
            "status": project.status,
            "business_model": _business_model(project),
            "product_category": project.category,
            "target_audience": _target_audience(self._session, project),
            "growth_objectives": _growth_objectives(
                self._session, project.id
            ),
            "integrations": integrations,
            "autonomous_capabilities": _autonomous_capabilities(
                self._session, project
            ),
            "operational_constraints": _operational_constraints(
                self._session, project, integrations
            ),
            "active_strategies": self._active_strategies(project.id),
        }
        profile["missing_information"] = _completeness(profile)
        return profile

    def _active_strategies(self, project_id: str) -> list[dict[str, Any]]:
        strategies = self._session.scalars(
            select(GrowthStrategy)
            .where(GrowthStrategy.project_id == project_id)
            .order_by(GrowthStrategy.created_at.desc())
            .limit(10)
        ).all()
        return [
            {"id": s.id, "name": s.name, "status": s.status}
            for s in strategies
        ]

    def project_profile(self, project: Project) -> dict[str, Any]:
        return self._profile(project)

    def overview(self, owner: Optional[str] = None) -> dict[str, Any]:
        query = select(Project).order_by(Project.created_at)
        if owner:
            query = query.where(Project.owner == owner)
        projects = self._session.scalars(query).all()
        items = []
        for p in projects:
            profile = self._profile(p)
            items.append(
                {
                    "project_id": p.id,
                    "slug": p.slug,
                    "name": p.name,
                    "status": p.status,
                    "business_model": profile["business_model"]["value"],
                    "business_model_source": profile["business_model"][
                        "source"
                    ],
                    "product_category": p.category,
                    "target_audience": profile["target_audience"]["value"],
                    "integration_count": len(profile["integrations"]),
                    "active_loop_count": sum(
                        1
                        for lp in profile["autonomous_capabilities"]["loops"]
                        if lp["status"] == "active"
                    ),
                    "goal_count": len(profile["growth_objectives"]),
                    "missing_information": profile["missing_information"],
                }
            )
        return {"projects": items, "total": len(items)}

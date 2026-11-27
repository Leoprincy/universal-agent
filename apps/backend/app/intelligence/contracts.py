"""Structured-output contracts for intelligence tasks (Stage 6).

Model responses are validated against these schemas; malformed output is
retried once, then fails the run safely. Nothing here executes anything.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class FindingDraft(BaseModel):
    kind: Literal[
        "product_context", "market", "competitor", "customer",
        "finding", "other",
    ] = "finding"
    title: str = Field(min_length=3, max_length=300)
    content: str = Field(min_length=10, max_length=4000)
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    source_ref: Optional[str] = Field(default=None, max_length=500)


class FindingsBatch(BaseModel):
    findings: list[FindingDraft] = Field(default_factory=list, max_length=20)


class OpportunityDraft(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    problem_statement: str = Field(min_length=10, max_length=4000)
    hypothesis: str = Field(min_length=10, max_length=4000)
    proposed_mechanism: str = Field(min_length=10, max_length=4000)
    target_audience: str = Field(min_length=3, max_length=2000)
    category: Literal[
        "acquisition", "activation", "retention", "referral",
        "revenue", "experimentation",
    ] = "acquisition"
    estimated_impact: Literal["low", "medium", "high", "critical"] = "medium"
    estimated_effort: Literal["low", "medium", "high"] = "medium"
    # Optional finer-grained estimates used by the deterministic scorer.
    # Absent values fall back to neutral/effort-derived defaults — they are
    # hypotheses, never facts.
    estimated_cost: Optional[Literal["low", "medium", "high"]] = None
    time_to_validate: Optional[Literal["days", "weeks", "months"]] = None
    confidence_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    validation_method: Optional[str] = Field(default=None, max_length=2000)
    evidence_refs: list[str] = Field(default_factory=list, max_length=20)
    dependencies: list[str] = Field(default_factory=list, max_length=10)
    risks: list[str] = Field(default_factory=list, max_length=10)
    suggested_next_action: Optional[str] = Field(default=None, max_length=2000)
    unsupported_assumptions: list[str] = Field(default_factory=list, max_length=10)


class OpportunitiesBatch(BaseModel):
    opportunities: list[OpportunityDraft] = Field(
        default_factory=list, max_length=10
    )


class ProposedActionDraft(BaseModel):
    action: str = Field(min_length=3, max_length=500)
    requires_approval: bool = True
    reason: Optional[str] = Field(default=None, max_length=500)


class StrategyDraft(BaseModel):
    name: str = Field(min_length=3, max_length=200)
    description: Optional[str] = Field(default=None, max_length=4000)
    strategic_vision: str = Field(min_length=10, max_length=4000)
    target_audience: str = Field(min_length=3, max_length=2000)
    time_horizon: str = Field(min_length=1, max_length=50)
    kpis: list[str] = Field(default_factory=list, max_length=10)
    milestones: list[str] = Field(default_factory=list, max_length=10)
    success_criteria: Optional[str] = Field(default=None, max_length=2000)
    failure_conditions: Optional[str] = Field(default=None, max_length=2000)
    proposed_actions: list[ProposedActionDraft] = Field(
        default_factory=list, max_length=10
    )
    budget_assumptions: Optional[str] = Field(default=None, max_length=2000)
    value_proposition: Optional[str] = Field(default=None, max_length=2000)
    channels: list[str] = Field(default_factory=list, max_length=10)
    baseline: Optional[str] = Field(default=None, max_length=2000)
    resource_assumptions: Optional[str] = Field(default=None, max_length=2000)


# task name -> (pydantic model, JSON schema hint embedded in prompts)
TASK_SCHEMAS: dict[str, type[BaseModel]] = {
    "research_synthesis": FindingsBatch,
    "opportunity_generation": OpportunitiesBatch,
    "strategy_draft": StrategyDraft,
}

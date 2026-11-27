"""Stage 6 intelligence API schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ResearchParameters(BaseModel):
    """Optional structured scope for a research run.

    All fields optional — the same run shape works for any project. These
    steer query generation and synthesis; they never bypass validation.
    """

    target_audience: Optional[str] = Field(default=None, max_length=500)
    geography: Optional[str] = Field(default=None, max_length=200)
    market_category: Optional[str] = Field(default=None, max_length=200)
    competitors: list[str] = Field(default_factory=list, max_length=5)
    constraints: Optional[str] = Field(default=None, max_length=1000)


class IntelligenceRunCreate(BaseModel):
    objective: str = Field(min_length=10, max_length=2000)
    autonomy_level: int = Field(default=1, ge=0, le=4)
    source_urls: list[str] = Field(default_factory=list, max_length=3)
    max_model_calls: Optional[int] = Field(default=None, ge=1, le=50)
    parameters: Optional[ResearchParameters] = None


class IntelligenceRunStepResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    seq: int
    step: str
    status: str
    detail_json: Optional[dict[str, Any]] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None


class KnowledgeItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: str
    title: str
    content: str
    provenance: str
    source_ref: Optional[str] = None
    confidence: Optional[float] = None
    last_verified_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    stale: bool = False
    metadata_json: Optional[dict[str, Any]] = None
    created_at: datetime


class UsageRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    task: str
    provider: str
    model: Optional[str] = None
    simulated: bool
    status: str
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    estimated_cost: Optional[float] = None
    currency: Optional[str] = None
    cost_source: str
    duration_ms: Optional[int] = None
    attempt: int
    error: Optional[str] = None
    created_at: datetime


class UsageSummaryResponse(BaseModel):
    project_id: str
    total_calls: int
    successful_calls: int
    failed_calls: int
    invalid_output_calls: int
    simulated_calls: int
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    estimated_cost: Optional[float] = None
    cost_source: str
    by_provider: dict[str, Any]


class IntelligenceRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    objective: str
    parameters_json: Optional[dict[str, Any]] = None
    autonomy_level: int
    provider: str
    model: Optional[str] = None
    status: str
    job_id: Optional[str] = None
    max_model_calls: int
    model_calls_used: int
    error: Optional[str] = None
    result_summary: Optional[str] = None
    created_by: str
    created_at: datetime
    started_at: Optional[datetime] = None
    deadline_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None


class IntelligenceRunDetailResponse(BaseModel):
    run: IntelligenceRunResponse
    steps: list[IntelligenceRunStepResponse]
    knowledge: list[KnowledgeItemResponse]
    opportunities: list[dict[str, Any]]
    strategies: list[dict[str, Any]]
    usage: list[UsageRecordResponse] = []


class IntelligenceRunListResponse(BaseModel):
    items: list[IntelligenceRunResponse]
    total: int
    limit: int
    offset: int


class KnowledgeListResponse(BaseModel):
    items: list[KnowledgeItemResponse]
    total: int
    limit: int
    offset: int

"""Stage 8 prospecting schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

ProspectType = Literal[
    "organization", "business", "employer", "partner",
    "customer_prospect", "other",
]
QualStatus = Literal[
    "discovered", "under_review", "qualified", "disqualified", "archived",
]
VerifStatus = Literal[
    "unverified", "partially_verified", "verified", "verification_failed",
]


class TargetProfileBase(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=4000)
    target_type: str = Field(default="organization", max_length=40)
    industries: list[str] = Field(default_factory=list, max_length=30)
    target_audience: Optional[str] = Field(default=None, max_length=2000)
    org_sizes: list[str] = Field(default_factory=list, max_length=10)
    geography: Optional[str] = Field(default=None, max_length=200)
    locations: list[str] = Field(default_factory=list, max_length=30)
    products_services: Optional[str] = Field(default=None, max_length=2000)
    business_needs: Optional[str] = Field(default=None, max_length=2000)
    desired_characteristics: list[str] = Field(
        default_factory=list, max_length=30)
    excluded_industries: list[str] = Field(default_factory=list, max_length=30)
    excluded_types: list[str] = Field(default_factory=list, max_length=20)
    qualification_criteria: dict[str, Any] = Field(default_factory=dict)
    keywords: list[str] = Field(default_factory=list, max_length=30)
    search_constraints: Optional[str] = Field(default=None, max_length=1000)
    min_qualification_score: float = Field(default=0.0, ge=0.0, le=100.0)
    is_active: bool = True


class TargetProfileCreate(TargetProfileBase):
    pass


class TargetProfileUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=4000)
    target_type: Optional[str] = Field(default=None, max_length=40)
    industries: Optional[list[str]] = Field(default=None, max_length=30)
    target_audience: Optional[str] = Field(default=None, max_length=2000)
    org_sizes: Optional[list[str]] = Field(default=None, max_length=10)
    geography: Optional[str] = Field(default=None, max_length=200)
    locations: Optional[list[str]] = Field(default=None, max_length=30)
    products_services: Optional[str] = Field(default=None, max_length=2000)
    business_needs: Optional[str] = Field(default=None, max_length=2000)
    desired_characteristics: Optional[list[str]] = Field(
        default=None, max_length=30)
    excluded_industries: Optional[list[str]] = Field(
        default=None, max_length=30)
    excluded_types: Optional[list[str]] = Field(default=None, max_length=20)
    qualification_criteria: Optional[dict[str, Any]] = None
    keywords: Optional[list[str]] = Field(default=None, max_length=30)
    search_constraints: Optional[str] = Field(default=None, max_length=1000)
    min_qualification_score: Optional[float] = Field(
        default=None, ge=0.0, le=100.0)
    is_active: Optional[bool] = None


class TargetProfileResponse(TargetProfileBase):
    id: str
    project_id: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TargetProfileListResponse(BaseModel):
    items: list[TargetProfileResponse]
    total: int


class DiscoveryRunCreate(BaseModel):
    target_profile_id: str = Field(min_length=1, max_length=36)
    max_queries: int = Field(default=4, ge=1, le=8)
    results_per_query: int = Field(default=8, ge=1, le=20)
    max_pages: int = Field(default=6, ge=0, le=15)
    max_candidates: int = Field(default=15, ge=1, le=40)
    use_model_enrichment: bool = False


class DiscoveryRunResponse(BaseModel):
    id: str
    project_id: str
    target_profile_id: Optional[str]
    job_id: Optional[str]
    status: str
    parameters_json: Optional[dict[str, Any]]
    stats_json: Optional[dict[str, Any]]
    error: Optional[str]
    created_by: str
    created_at: datetime
    started_at: Optional[datetime]
    finished_at: Optional[datetime]

    model_config = {"from_attributes": True}


class DiscoveryRunListResponse(BaseModel):
    items: list[DiscoveryRunResponse]
    total: int
    limit: int
    offset: int


class MapsScrapeCreate(BaseModel):
    """Google Maps scrape request — one query per line semantics."""
    queries: list[str] = Field(min_length=1, max_length=50)
    email: bool = False
    depth: int = Field(default=1, ge=1, le=10)
    target_profile_id: Optional[str] = Field(default=None, max_length=36)


class MapsScrapeResponse(BaseModel):
    job_id: str
    status: str


class ProspectEvidenceResponse(BaseModel):
    id: str
    prospect_id: str
    project_id: str
    source_url: Optional[str]
    source_title: Optional[str]
    source_provider: Optional[str]
    evidence_type: str
    evidence_text: Optional[str]
    evidence_timestamp: Optional[datetime]
    fetched_at: Optional[datetime]
    verification_status: str
    metadata: Optional[dict[str, Any]] = Field(
        default=None, validation_alias="metadata_json")
    created_at: datetime

    model_config = {"from_attributes": True, "populate_by_name": True}


class ProspectResponse(BaseModel):
    id: str
    project_id: str
    target_profile_id: Optional[str]
    name: str
    normalized_name: Optional[str]
    prospect_type: str
    website: Optional[str]
    normalized_domain: Optional[str]
    description: Optional[str]
    industry: Optional[str]
    geography: Optional[str]
    location: Optional[str]
    qualification_score: Optional[float]
    qualification_status: str
    verification_status: str
    discovery_source: Optional[str]
    first_discovered_at: Optional[datetime]
    last_discovered_at: Optional[datetime]
    last_verified_at: Optional[datetime]
    review_notes: Optional[str]
    metadata: Optional[dict[str, Any]] = Field(
        default=None, validation_alias="metadata_json")
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True, "populate_by_name": True}


class ProspectListResponse(BaseModel):
    items: list[ProspectResponse]
    total: int
    limit: int
    offset: int


class ProspectDetailResponse(ProspectResponse):
    evidence: list[ProspectEvidenceResponse] = Field(default_factory=list)


class ProspectReviewUpdate(BaseModel):
    qualification_status: Optional[QualStatus] = None
    verification_status: Optional[VerifStatus] = None
    review_notes: Optional[str] = Field(default=None, max_length=4000)
    tags: Optional[list[str]] = Field(default=None, max_length=20)

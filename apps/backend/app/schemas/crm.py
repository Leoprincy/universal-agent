"""Stage 9 CRM schemas — Pydantic contracts for the CRM API."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class OrgCreate(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    website: Optional[str] = Field(default=None, max_length=2048)
    industry: Optional[str] = Field(default=None, max_length=200)
    org_type: str = Field(default="organization", max_length=40)
    geography: Optional[str] = Field(default=None, max_length=200)
    description: Optional[str] = Field(default=None, max_length=4000)
    prospect_id: Optional[str] = None
    verification_status: str = Field(default="unverified", max_length=30)
    provenance: Optional[str] = Field(default=None, max_length=200)


class OrgUpdate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=300)
    website: Optional[str] = Field(default=None, max_length=2048)
    industry: Optional[str] = Field(default=None, max_length=200)
    org_type: Optional[str] = Field(default=None, max_length=40)
    geography: Optional[str] = Field(default=None, max_length=200)
    description: Optional[str] = Field(default=None, max_length=4000)
    verification_status: Optional[str] = Field(default=None, max_length=30)
    notes: Optional[str] = Field(default=None, max_length=2000)


class OrgOut(BaseModel):
    id: str
    project_id: str
    prospect_id: Optional[str]
    name: str
    website: Optional[str]
    industry: Optional[str]
    org_type: str
    geography: Optional[str]
    description: Optional[str]
    identity_confidence: Optional[float]
    verification_status: str
    provenance: Optional[str]
    contact_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ContactCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    organization_id: Optional[str] = None
    prospect_id: Optional[str] = None
    role: Optional[str] = Field(default=None, max_length=120)
    email: Optional[str] = Field(default=None, max_length=300)
    phone: Optional[str] = Field(default=None, max_length=60)
    profile_url: Optional[str] = Field(default=None, max_length=2048)
    location: Optional[str] = Field(default=None, max_length=200)
    source: Optional[str] = Field(default=None, max_length=200)
    verification_status: str = Field(default="unverified", max_length=30)
    notes: Optional[str] = Field(default=None, max_length=2000)


class ContactUpdate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=200)
    organization_id: Optional[str] = None
    prospect_id: Optional[str] = None
    role: Optional[str] = Field(default=None, max_length=120)
    email: Optional[str] = Field(default=None, max_length=300)
    phone: Optional[str] = Field(default=None, max_length=60)
    profile_url: Optional[str] = Field(default=None, max_length=2048)
    location: Optional[str] = Field(default=None, max_length=200)
    verification_status: Optional[str] = Field(default=None, max_length=30)
    notes: Optional[str] = Field(default=None, max_length=2000)


class ContactOut(BaseModel):
    id: str
    project_id: str
    organization_id: Optional[str]
    prospect_id: Optional[str]
    name: str
    role: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    profile_url: Optional[str]
    location: Optional[str]
    source: Optional[str]
    verification_status: str
    notes: Optional[str]
    organization_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# Lifecycle: NEW → QUALIFIED → CONTACTED → ENGAGED → CONVERTED | LOST
LIFECYCLE_STAGES = ["new", "qualified", "contacted", "engaged",
                    "converted", "lost"]
LIFECYCLE_TRANSITIONS = {
    "new": {"qualified", "lost"},
    "qualified": {"contacted", "lost", "new"},
    "contacted": {"engaged", "lost", "qualified"},
    "engaged": {"converted", "lost", "contacted"},
    "converted": {"lost"},          # reopen via lost -> qualified path
    "lost": {"qualified", "new"},   # reopen
}


class LifecycleTransition(BaseModel):
    to_status: str = Field(min_length=1, max_length=30)
    reason: Optional[str] = Field(default=None, max_length=2000)
    actor: str = Field(default="user", max_length=100)


class LifecycleHistoryOut(BaseModel):
    id: str
    prospect_id: str
    from_status: Optional[str]
    to_status: str
    reason: Optional[str]
    actor: str
    created_at: datetime

    model_config = {"from_attributes": True}


class InteractionCreate(BaseModel):
    prospect_id: Optional[str] = None
    organization_id: Optional[str] = None
    contact_id: Optional[str] = None
    interaction_type: str = Field(
        min_length=1, max_length=40,
        description="email|call|meeting|message|followup|note|demo|"
                    "partnership|other")
    direction: str = Field(default="internal", max_length=20,
                           description="inbound|outbound|internal")
    occurred_at: datetime
    summary: str = Field(min_length=1, max_length=500)
    notes: Optional[str] = Field(default=None, max_length=4000)
    outcome: Optional[str] = Field(default=None, max_length=200)
    next_action: Optional[str] = Field(default=None, max_length=300)
    source: Optional[str] = Field(default=None, max_length=120)


class InteractionOut(BaseModel):
    id: str
    project_id: str
    prospect_id: Optional[str]
    organization_id: Optional[str]
    contact_id: Optional[str]
    interaction_type: str
    direction: str
    occurred_at: datetime
    summary: str
    notes: Optional[str]
    outcome: Optional[str]
    next_action: Optional[str]
    source: Optional[str]
    created_by: str
    created_at: datetime

    model_config = {"from_attributes": True}


class FollowupCreate(BaseModel):
    prospect_id: Optional[str] = None
    organization_id: Optional[str] = None
    contact_id: Optional[str] = None
    action: str = Field(min_length=1, max_length=300)
    reason: Optional[str] = Field(default=None, max_length=2000)
    priority: str = Field(default="normal", max_length=20)
    due_at: Optional[datetime] = None


class FollowupUpdate(BaseModel):
    status: Optional[str] = Field(default=None, max_length=20)
    action: Optional[str] = Field(default=None, max_length=300)
    reason: Optional[str] = Field(default=None, max_length=2000)
    priority: Optional[str] = Field(default=None, max_length=20)
    due_at: Optional[datetime] = None


class FollowupOut(BaseModel):
    id: str
    project_id: str
    prospect_id: Optional[str]
    organization_id: Optional[str]
    contact_id: Optional[str]
    action: str
    reason: Optional[str]
    priority: str
    due_at: Optional[datetime]
    status: str
    source: str
    dedup_key: Optional[str]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DraftCreate(BaseModel):
    prospect_id: Optional[str] = None
    organization_id: Optional[str] = None
    contact_id: Optional[str] = None
    draft_type: str = Field(
        default="custom", max_length=40,
        description="intro|partnership|followup|meeting|product|"
                    "reengagement|custom")
    subject: Optional[str] = Field(default=None, max_length=300)
    body: str = Field(min_length=1, max_length=8000)
    generation_source: str = Field(default="manual", max_length=30)


class DraftUpdate(BaseModel):
    subject: Optional[str] = Field(default=None, max_length=300)
    body: Optional[str] = Field(default=None, max_length=8000)
    status: Optional[str] = Field(default=None, max_length=20)


class DraftOut(BaseModel):
    id: str
    project_id: str
    prospect_id: Optional[str]
    organization_id: Optional[str]
    contact_id: Optional[str]
    draft_type: str
    subject: Optional[str]
    body: str
    generation_source: str
    context_refs: Optional[dict[str, Any]]
    status: str
    created_by: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ConversionCreate(BaseModel):
    prospect_id: Optional[str] = None
    organization_id: Optional[str] = None
    contact_id: Optional[str] = None
    outcome: str = Field(description="converted|lost")
    conversion_type: Optional[str] = Field(default=None, max_length=60)
    occurred_at: datetime
    value: Optional[float] = None
    currency: Optional[str] = Field(default=None, max_length=3)
    loss_reason: Optional[str] = Field(default=None, max_length=2000)
    notes: Optional[str] = Field(default=None, max_length=2000)
    source: Optional[str] = Field(default=None, max_length=120)


class ConversionOut(BaseModel):
    id: str
    project_id: str
    prospect_id: Optional[str]
    organization_id: Optional[str]
    contact_id: Optional[str]
    outcome: str
    conversion_type: Optional[str]
    occurred_at: datetime
    value: Optional[float]
    currency: Optional[str]
    loss_reason: Optional[str]
    notes: Optional[str]
    source: Optional[str]
    created_by: str
    created_at: datetime

    model_config = {"from_attributes": True}


class RelationshipSummary(BaseModel):
    prospect_id: str
    prospect_name: str
    lifecycle_status: str
    identity_confidence: Optional[float]
    identity_classification: Optional[str]
    verification_status: Optional[str]
    qualification_score: Optional[int]
    engagement_level: str           # none|low|medium|high
    last_interaction_at: Optional[datetime]
    open_followups: int
    pending_drafts: int
    known_interests: list[str]
    missing_info: list[str]
    recommended_action: Optional[str]
    risks: list[str]


class CrmStats(BaseModel):
    total_prospects: int
    by_lifecycle: dict[str, int]
    organizations: int
    contacts: int
    interactions: int
    pending_followups: int
    overdue_followups: int
    drafts: int
    conversions: int
    losses: int


class GenerateFollowupsRequest(BaseModel):
    prospect_id: Optional[str] = None
    max_per_prospect: int = Field(default=3, ge=1, le=10)

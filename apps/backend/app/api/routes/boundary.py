"""Boundary Intelligence API routes for advanced loophole analysis."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session, get_current_identity, get_settings
from app.services.policy_analyzer import PolicyAnalyzer
from app.services.adversarial import AdversarialReasoner
from app.services.capability_combiner import CapabilityCombiner
from app.database.models import (
    PolicyDocument,
    ExtractedRule,
    Capability,
    CapabilityCombination,
    AdversarialAnalysis,
)

router = APIRouter(prefix="/boundary", tags=["boundary-intelligence"])


# ── Request/Response Models ────────────────────────────────────────────────


class PolicyDocumentCreate(BaseModel):
    """Create a policy document."""
    title: str = Field(..., min_length=1, max_length=300)
    document_type: str = Field(default="policy")
    content_text: str = Field(..., min_length=1)
    source_url: Optional[str] = None
    source_name: Optional[str] = None


class PolicyDocumentResponse(BaseModel):
    """Policy document response."""
    id: str
    project_id: str
    title: str
    document_type: str
    source_url: Optional[str]
    source_name: Optional[str]
    content_hash: str
    analysis_status: str
    analysis_completed_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime


class ExtractedRuleResponse(BaseModel):
    """Extracted rule response."""
    id: str
    document_id: str
    project_id: str
    rule_type: str
    statement: str
    original_text: str
    section: Optional[str]
    paragraph: Optional[int]
    confidence: float
    ambiguity_score: float
    requires_review: bool
    related_rules: Optional[dict[str, Any]]
    created_at: datetime


class CapabilityCreate(BaseModel):
    """Create a capability."""
    name: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=1)
    category: str = Field(..., min_length=1, max_length=50)
    inputs: Optional[dict[str, Any]] = None
    outputs: Optional[dict[str, Any]] = None
    dependencies: Optional[dict[str, Any]] = None
    preconditions: Optional[dict[str, Any]] = None
    restrictions: Optional[dict[str, Any]] = None
    permissions: Optional[dict[str, Any]] = None
    resources: Optional[dict[str, Any]] = None
    side_effects: Optional[dict[str, Any]] = None


class CapabilityResponse(BaseModel):
    """Capability response."""
    id: str
    project_id: str
    name: str
    description: str
    category: str
    inputs: Optional[dict[str, Any]]
    outputs: Optional[dict[str, Any]]
    dependencies: Optional[dict[str, Any]]
    preconditions: Optional[dict[str, Any]]
    restrictions: Optional[dict[str, Any]]
    permissions: Optional[dict[str, Any]]
    resources: Optional[dict[str, Any]]
    side_effects: Optional[dict[str, Any]]
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CapabilityCombinationResponse(BaseModel):
    """Capability combination response."""
    id: str
    project_id: str
    capability_ids: list[str]
    combined_name: str
    combined_description: str
    expected_outcome: str
    technical_feasible: bool
    technical_limitations: Optional[dict[str, Any]]
    required_conditions: Optional[dict[str, Any]]
    authorization_status: str
    applicable_rules: Optional[dict[str, Any]]
    permission_requirements: Optional[dict[str, Any]]
    requires_human_review: bool
    confidence: float
    permission_level: str
    status: str
    created_at: datetime
    updated_at: datetime


class AdversarialAnalysisResponse(BaseModel):
    """Adversarial analysis response."""
    id: str
    project_id: str
    document_id: Optional[str]
    constraint_id: Optional[str]
    analysis_type: str
    findings: dict[str, Any]
    confidence: float
    evidence_refs: Optional[dict[str, Any]]
    contradictions_found: int
    ambiguities_found: int
    status: str
    requires_review: bool
    created_at: datetime


# ── Policy Document Endpoints ──────────────────────────────────────────────


@router.post("/projects/{project_id}/documents", response_model=PolicyDocumentResponse)
def create_document(
    project_id: str,
    data: PolicyDocumentCreate,
    db: Session = Depends(get_db_session),
    settings=Depends(get_settings),
    user=Depends(get_current_identity),
):
    """Create a new policy document."""
    analyzer = PolicyAnalyzer(db, settings)
    document = analyzer.create_document(
        project_id=project_id,
        title=data.title,
        content_text=data.content_text,
        document_type=data.document_type,
        source_url=data.source_url,
        source_name=data.source_name,
    )
    return _document_to_response(document)


@router.get("/projects/{project_id}/documents", response_model=list[PolicyDocumentResponse])
def list_documents(
    project_id: str,
    document_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db_session),
    settings=Depends(get_settings),
    user=Depends(get_current_identity),
):
    """List policy documents for a project."""
    analyzer = PolicyAnalyzer(db, None)
    documents = analyzer.list_documents(
        project_id=project_id,
        document_type=document_type,
        status=status,
        limit=limit,
        offset=offset,
    )
    return [_document_to_response(d) for d in documents]


@router.get("/documents/{document_id}", response_model=PolicyDocumentResponse)
def get_document(
    document_id: str,
    db: Session = Depends(get_db_session),
    settings=Depends(get_settings),
    user=Depends(get_current_identity),
):
    """Get a specific policy document."""
    analyzer = PolicyAnalyzer(db, None)
    document = analyzer.get_document(document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    return _document_to_response(document)


@router.post("/documents/{document_id}/analyze")
async def analyze_document(
    document_id: str,
    use_llm: bool = Query(True),
    db: Session = Depends(get_db_session),
    settings=Depends(get_settings),
    user=Depends(get_current_identity),
):
    """Analyze a policy document to extract rules."""
    analyzer = PolicyAnalyzer(db, settings)
    try:
        result = await analyzer.analyze_document(document_id, use_llm=use_llm)
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/documents/{document_id}/rules", response_model=list[ExtractedRuleResponse])
def get_document_rules(
    document_id: str,
    rule_type: Optional[str] = Query(None),
    db: Session = Depends(get_db_session),
    settings=Depends(get_settings),
    user=Depends(get_current_identity),
):
    """Get extracted rules for a document."""
    analyzer = PolicyAnalyzer(db, None)
    rules = analyzer.get_extracted_rules(document_id, rule_type)
    return [_rule_to_response(r) for r in rules]


# ── Capability Endpoints ───────────────────────────────────────────────────


@router.post("/projects/{project_id}/capabilities", response_model=CapabilityResponse)
def create_capability(
    project_id: str,
    data: CapabilityCreate,
    db: Session = Depends(get_db_session),
    settings=Depends(get_settings),
    user=Depends(get_current_identity),
):
    """Create a new capability."""
    combiner = CapabilityCombiner(db, None)
    capability = combiner.create_capability(
        project_id=project_id,
        name=data.name,
        description=data.description,
        category=data.category,
        inputs=data.inputs,
        outputs=data.outputs,
        dependencies=data.dependencies,
        preconditions=data.preconditions,
        restrictions=data.restrictions,
        permissions=data.permissions,
        resources=data.resources,
        side_effects=data.side_effects,
    )
    return _capability_to_response(capability)


@router.get("/projects/{project_id}/capabilities", response_model=list[CapabilityResponse])
def list_capabilities(
    project_id: str,
    category: Optional[str] = Query(None),
    is_active: Optional[bool] = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db_session),
    settings=Depends(get_settings),
    user=Depends(get_current_identity),
):
    """List capabilities for a project."""
    combiner = CapabilityCombiner(db, None)
    capabilities = combiner.list_capabilities(
        project_id=project_id,
        category=category,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )
    return [_capability_to_response(c) for c in capabilities]


@router.get("/capabilities/{capability_id}", response_model=CapabilityResponse)
def get_capability(
    capability_id: str,
    db: Session = Depends(get_db_session),
    settings=Depends(get_settings),
    user=Depends(get_current_identity),
):
    """Get a specific capability."""
    combiner = CapabilityCombiner(db, None)
    capability = combiner.get_capability(capability_id)
    if not capability:
        raise HTTPException(status_code=404, detail="Capability not found")
    return _capability_to_response(capability)


@router.post("/projects/{project_id}/combinations/analyze")
async def analyze_combinations(
    project_id: str,
    max_combinations: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db_session),
    settings=Depends(get_settings),
    user=Depends(get_current_identity),
):
    """Analyze capability combinations."""
    combiner = CapabilityCombiner(db, settings)
    try:
        combinations = await combiner.analyze_combinations(
            project_id=project_id,
            max_combinations=max_combinations,
        )
        return [_combination_to_response(c) for c in combinations]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/projects/{project_id}/combinations", response_model=list[CapabilityCombinationResponse])
def list_combinations(
    project_id: str,
    status: Optional[str] = Query(None),
    permission_level: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db_session),
    settings=Depends(get_settings),
    user=Depends(get_current_identity),
):
    """List capability combinations for a project."""
    combiner = CapabilityCombiner(db, None)
    combinations = combiner.list_combinations(
        project_id=project_id,
        status=status,
        permission_level=permission_level,
        limit=limit,
        offset=offset,
    )
    return [_combination_to_response(c) for c in combinations]


# ── Adversarial Analysis Endpoints ─────────────────────────────────────────


@router.post("/documents/{document_id}/adversarial")
async def analyze_document_adversarial(
    document_id: str,
    analysis_type: str = Query("alternative_interpretation"),
    db: Session = Depends(get_db_session),
    settings=Depends(get_settings),
    user=Depends(get_current_identity),
):
    """Perform adversarial analysis on a document."""
    reasoner = AdversarialReasoner(db, settings)
    try:
        analysis = await reasoner.analyze_document(document_id, analysis_type)
        return _analysis_to_response(analysis)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/projects/{project_id}/analyses", response_model=list[AdversarialAnalysisResponse])
def list_analyses(
    project_id: str,
    document_id: Optional[str] = Query(None),
    analysis_type: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db_session),
    settings=Depends(get_settings),
    user=Depends(get_current_identity),
):
    """List adversarial analyses for a project."""
    reasoner = AdversarialReasoner(db, None)
    analyses = reasoner.list_analyses(
        project_id=project_id,
        document_id=document_id,
        analysis_type=analysis_type,
        limit=limit,
        offset=offset,
    )
    return [_analysis_to_response(a) for a in analyses]


@router.get("/analyses/{analysis_id}", response_model=AdversarialAnalysisResponse)
def get_analysis(
    analysis_id: str,
    db: Session = Depends(get_db_session),
    settings=Depends(get_settings),
    user=Depends(get_current_identity),
):
    """Get a specific analysis."""
    reasoner = AdversarialReasoner(db, None)
    analysis = reasoner.get_analysis(analysis_id)
    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return _analysis_to_response(analysis)


# ── Helper Functions ───────────────────────────────────────────────────────


def _document_to_response(document: PolicyDocument) -> PolicyDocumentResponse:
    """Convert document model to response."""
    return PolicyDocumentResponse(
        id=document.id,
        project_id=document.project_id,
        title=document.title,
        document_type=document.document_type,
        source_url=document.source_url,
        source_name=document.source_name,
        content_hash=document.content_hash,
        analysis_status=document.analysis_status,
        analysis_completed_at=document.analysis_completed_at,
        created_at=document.created_at,
        updated_at=document.updated_at,
    )


def _rule_to_response(rule: ExtractedRule) -> ExtractedRuleResponse:
    """Convert rule model to response."""
    return ExtractedRuleResponse(
        id=rule.id,
        document_id=rule.document_id,
        project_id=rule.project_id,
        rule_type=rule.rule_type,
        statement=rule.statement,
        original_text=rule.original_text,
        section=rule.section,
        paragraph=rule.paragraph,
        confidence=float(rule.confidence),
        ambiguity_score=float(rule.ambiguity_score),
        requires_review=rule.requires_review,
        related_rules=rule.related_rules_json,
        created_at=rule.created_at,
    )


def _capability_to_response(capability: Capability) -> CapabilityResponse:
    """Convert capability model to response."""
    return CapabilityResponse(
        id=capability.id,
        project_id=capability.project_id,
        name=capability.name,
        description=capability.description,
        category=capability.category,
        inputs=capability.inputs_json,
        outputs=capability.outputs_json,
        dependencies=capability.dependencies_json,
        preconditions=capability.preconditions_json,
        restrictions=capability.restrictions_json,
        permissions=capability.permissions_json,
        resources=capability.resources_json,
        side_effects=capability.side_effects_json,
        is_active=capability.is_active,
        created_at=capability.created_at,
        updated_at=capability.updated_at,
    )


def _coerce_json_dict(value: Any) -> Optional[dict[str, Any]]:
    """Coerce stored JSON values (possibly strings from LLM output) to dict."""
    if value is None or isinstance(value, dict):
        return value
    if isinstance(value, list):
        return {"items": value}
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, dict):
                return parsed
            if isinstance(parsed, list):
                return {"items": parsed}
        except (ValueError, TypeError):
            pass
        return {"note": value[:2000]}
    return {"value": str(value)[:2000]}


def _combination_to_response(combination: CapabilityCombination) -> CapabilityCombinationResponse:
    """Convert combination model to response."""
    return CapabilityCombinationResponse(
        id=combination.id,
        project_id=combination.project_id,
        capability_ids=combination.capability_ids_json,
        combined_name=combination.combined_name,
        combined_description=combination.combined_description,
        expected_outcome=combination.expected_outcome,
        technical_feasible=combination.technical_feasible,
        technical_limitations=_coerce_json_dict(combination.technical_limitations_json),
        required_conditions=_coerce_json_dict(combination.required_conditions_json),
        authorization_status=combination.authorization_status,
        applicable_rules=_coerce_json_dict(combination.applicable_rules_json),
        permission_requirements=_coerce_json_dict(combination.permission_requirements_json),
        requires_human_review=combination.requires_human_review,
        confidence=float(combination.confidence),
        permission_level=combination.permission_level,
        status=combination.status,
        created_at=combination.created_at,
        updated_at=combination.updated_at,
    )


def _analysis_to_response(analysis: AdversarialAnalysis) -> AdversarialAnalysisResponse:
    """Convert analysis model to response."""
    return AdversarialAnalysisResponse(
        id=analysis.id,
        project_id=analysis.project_id,
        document_id=analysis.document_id,
        constraint_id=analysis.constraint_id,
        analysis_type=analysis.analysis_type,
        findings=analysis.findings_json,
        confidence=float(analysis.confidence),
        evidence_refs=analysis.evidence_refs_json,
        contradictions_found=analysis.contradictions_found,
        ambiguities_found=analysis.ambiguities_found,
        status=analysis.status,
        requires_review=analysis.requires_review,
        created_at=analysis.created_at,
    )

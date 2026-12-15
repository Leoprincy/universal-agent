"""Learning engine API routes.

Endpoints for evaluation, reflection, prompt management, and tool synthesis.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session, get_current_identity
from app.database.models import (
    TaskEvaluation,
    Reflection,
    PromptTemplate,
    PromptVersion,
    ToolDefinition,
    ImprovementCycle,
    LearningEffectiveness,
)
from app.services.evaluation_engine import EvaluationEngine
from app.services.reflection_engine import ReflectionEngine
from app.services.prompt_manager import PromptManager
from app.services.tool_synthesizer import ToolSynthesizer

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/learning", tags=["learning"])


# ── Request/Response Models ────────────────────────────────────────────────


class EvaluationResponse(BaseModel):
    id: str
    project_id: str
    evaluation_type: str
    target_id: str
    target_type: str
    overall_score: float
    confidence: float
    evaluator_type: str
    evaluation_version: str
    evaluated_at: datetime


class ReflectionResponse(BaseModel):
    id: str
    project_id: str
    trigger_type: str
    trigger_id: str
    expected_outcome: str
    actual_outcome: str
    confidence: float
    is_proven_cause: bool
    status: str
    created_at: datetime


class PromptTemplateResponse(BaseModel):
    id: str
    project_id: str
    name: str
    description: Optional[str]
    template_type: str
    status: str
    created_at: datetime


class PromptVersionResponse(BaseModel):
    id: str
    template_id: str
    project_id: str
    version_number: int
    prompt_text: str
    change_description: Optional[str]
    evaluation_score: Optional[float]
    evaluation_count: int
    is_baseline: bool
    is_candidate: bool
    status: str
    created_at: datetime


class ToolDefinitionResponse(BaseModel):
    id: str
    project_id: str
    name: str
    description: str
    version: int
    test_status: str
    approval_status: str
    status: str
    created_at: datetime


class ImprovementCycleResponse(BaseModel):
    id: str
    project_id: str
    improvement_type: str
    target_id: str
    target_type: str
    baseline_version_id: str
    candidate_version_id: str
    baseline_score: Optional[float]
    candidate_score: Optional[float]
    improvement_delta: Optional[float]
    status: str
    created_at: datetime


class LearningEffectivenessResponse(BaseModel):
    id: str
    project_id: str
    measurement_type: str
    measurement_target_id: str
    baseline_score: float
    post_improvement_score: float
    improvement_delta: float
    sample_size: int
    confidence: float
    is_significant: bool
    measured_at: datetime


# ── Request Models ─────────────────────────────────────────────────────────


class CreateReflectionRequest(BaseModel):
    trigger_type: str
    trigger_id: str
    expected_outcome: str
    actual_outcome: str


class CreatePromptTemplateRequest(BaseModel):
    name: str
    template_type: str
    description: Optional[str] = None


class CreatePromptVersionRequest(BaseModel):
    prompt_text: str
    created_by: str
    variables_json: Optional[dict[str, Any]] = None
    change_description: Optional[str] = None
    is_baseline: bool = False
    is_candidate: bool = False


class EvaluatePromptVersionRequest(BaseModel):
    score: float


class CreateToolRequest(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    code: dict[str, Any]
    required_scopes: Optional[dict[str, Any]] = None
    created_by: str = "system"


class TestToolRequest(BaseModel):
    test_cases: list[dict[str, Any]]


class IdentifyGapRequest(BaseModel):
    required_capability: str
    context: Optional[dict[str, Any]] = None


class GenerateToolRequest(BaseModel):
    tool_spec: dict[str, Any]


class ImprovementCycleRequest(BaseModel):
    improvement_type: str
    target_id: str
    target_type: str
    baseline_version_id: str
    candidate_version_id: str


# ── Evaluation Endpoints ────────────────────────────────────────────────────


@router.get("/projects/{project_id}/evaluations", response_model=list[EvaluationResponse])
async def get_evaluations(
    project_id: str,
    evaluation_type: Optional[str] = Query(None),
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get evaluations for a project."""
    engine = EvaluationEngine(db)
    evaluations = engine.get_evaluations(project_id, evaluation_type, limit)
    return evaluations


@router.get("/projects/{project_id}/evaluations/stats")
async def get_evaluation_stats(
    project_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get evaluation statistics for a project."""
    engine = EvaluationEngine(db)
    stats = engine.get_evaluation_stats(project_id)
    return stats


@router.post("/projects/{project_id}/evaluate/job/{job_id}", response_model=EvaluationResponse)
async def evaluate_job(
    project_id: str,
    job_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Evaluate a job."""
    from app.database.models import Job

    job = db.execute(
        select(Job).where(Job.id == job_id, Job.project_id == project_id)
    ).scalar_one_or_none()

    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    engine = EvaluationEngine(db)
    evaluation = engine.evaluate_job(job, project_id)
    return evaluation


@router.post("/projects/{project_id}/evaluate/experiment/{experiment_id}", response_model=EvaluationResponse)
async def evaluate_experiment(
    project_id: str,
    experiment_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Evaluate an experiment."""
    from app.database.models import Experiment

    experiment = db.execute(
        select(Experiment).where(
            Experiment.id == experiment_id, Experiment.project_id == project_id
        )
    ).scalar_one_or_none()

    if not experiment:
        raise HTTPException(status_code=404, detail="Experiment not found")

    engine = EvaluationEngine(db)
    evaluation = engine.evaluate_experiment(experiment, project_id)
    return evaluation


# ── Reflection Endpoints ────────────────────────────────────────────────────


@router.get("/projects/{project_id}/reflections", response_model=list[ReflectionResponse])
async def get_reflections(
    project_id: str,
    trigger_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get reflections for a project."""
    engine = ReflectionEngine(db)
    reflections = engine.get_reflections(project_id, trigger_type, status, limit)
    return reflections


@router.post("/projects/{project_id}/reflections", response_model=ReflectionResponse)
async def create_reflection(
    project_id: str,
    request: CreateReflectionRequest,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Create a reflection."""
    engine = ReflectionEngine(db)
    reflection = engine.create_reflection(
        project_id,
        request.trigger_type,
        request.trigger_id,
        request.expected_outcome,
        request.actual_outcome,
    )
    return reflection


@router.post("/projects/{project_id}/reflections/{reflection_id}/process", response_model=ReflectionResponse)
async def process_reflection(
    project_id: str,
    reflection_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Process a reflection."""
    engine = ReflectionEngine(db)
    try:
        reflection = engine.process_reflection(reflection_id, project_id)
        return reflection
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/projects/{project_id}/reflections/pending")
async def get_pending_reflections(
    project_id: str,
    limit: int = Query(10, le=100),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get pending reflections."""
    engine = ReflectionEngine(db)
    reflections = engine.get_pending_reflections(project_id, limit)
    return reflections


# ── Prompt Management Endpoints ─────────────────────────────────────────────


@router.get("/projects/{project_id}/prompts", response_model=list[PromptTemplateResponse])
async def get_prompt_templates(
    project_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get prompt templates for a project."""
    manager = PromptManager(db)
    templates = manager.get_templates(project_id)
    return templates


@router.post("/projects/{project_id}/prompts", response_model=PromptTemplateResponse)
async def create_prompt_template(
    project_id: str,
    request: CreatePromptTemplateRequest,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Create a prompt template."""
    manager = PromptManager(db)
    try:
        template = manager.create_template(
            project_id, request.name, request.template_type, request.description
        )
        return template
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/projects/{project_id}/prompts/{template_id}/versions", response_model=list[PromptVersionResponse])
async def get_prompt_versions(
    project_id: str,
    template_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get versions of a prompt template."""
    manager = PromptManager(db)
    versions = manager.get_template_versions(template_id, project_id)
    return versions


@router.post("/projects/{project_id}/prompts/{template_id}/versions", response_model=PromptVersionResponse)
async def create_prompt_version(
    project_id: str,
    template_id: str,
    request: CreatePromptVersionRequest,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Create a new prompt version."""
    manager = PromptManager(db)
    try:
        version = manager.create_version(
            template_id,
            project_id,
            request.prompt_text,
            request.created_by,
            request.variables_json,
            request.change_description,
            request.is_baseline,
            request.is_candidate,
        )
        return version
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/projects/{project_id}/prompts/versions/{version_id}/activate", response_model=PromptVersionResponse)
async def activate_prompt_version(
    project_id: str,
    version_id: str,
    activated_by: str = Query(...),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Activate a prompt version."""
    manager = PromptManager(db)
    try:
        version = manager.activate_version(version_id, project_id, activated_by)
        return version
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/projects/{project_id}/prompts/versions/{version_id}/rollback", response_model=PromptVersionResponse)
async def rollback_prompt_version(
    project_id: str,
    version_id: str,
    rolled_back_by: str = Query(...),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Rollback a prompt version."""
    manager = PromptManager(db)
    try:
        version = manager.rollback_version(version_id, project_id, rolled_back_by)
        return version
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/projects/{project_id}/prompts/versions/{version_id}/evaluate", response_model=PromptVersionResponse)
async def evaluate_prompt_version(
    project_id: str,
    version_id: str,
    request: EvaluatePromptVersionRequest,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Evaluate a prompt version."""
    manager = PromptManager(db)
    try:
        version = manager.evaluate_version(
            version_id, project_id, {"score": request.score}
        )
        return version
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/projects/{project_id}/prompts/compare")
async def compare_prompt_versions(
    project_id: str,
    baseline_version_id: str = Query(...),
    candidate_version_id: str = Query(...),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Compare two prompt versions."""
    manager = PromptManager(db)
    try:
        comparison = manager.compare_versions(
            baseline_version_id, candidate_version_id, project_id
        )
        return comparison
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ── Tool Synthesis Endpoints ────────────────────────────────────────────────


@router.get("/projects/{project_id}/tools", response_model=list[ToolDefinitionResponse])
async def get_tools(
    project_id: str,
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get tools for a project."""
    synthesizer = ToolSynthesizer(db)
    tools = synthesizer.get_tools(project_id, status)
    return tools


@router.post("/projects/{project_id}/tools/identify-gap")
async def identify_capability_gap(
    project_id: str,
    request: IdentifyGapRequest,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Identify a capability gap."""
    synthesizer = ToolSynthesizer(db)
    result = synthesizer.identify_capability_gap(
        project_id, request.required_capability, request.context or {}
    )
    return result


@router.post("/projects/{project_id}/tools/generate")
async def generate_tool(
    project_id: str,
    request: GenerateToolRequest,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Generate tool code from specification."""
    synthesizer = ToolSynthesizer(db)
    result = synthesizer.generate_tool_code(request.tool_spec, project_id)
    return result


@router.post("/projects/{project_id}/tools", response_model=ToolDefinitionResponse)
async def register_tool(
    project_id: str,
    request: CreateToolRequest,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Register a new tool."""
    synthesizer = ToolSynthesizer(db)
    tool = synthesizer.register_tool(
        project_id,
        request.name,
        request.description,
        request.input_schema,
        request.output_schema,
        request.code,
        request.required_scopes,
        request.created_by,
    )
    return tool


@router.post("/projects/{project_id}/tools/{tool_id}/test")
async def test_tool(
    project_id: str,
    tool_id: str,
    request: TestToolRequest,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Test a tool in sandbox."""
    synthesizer = ToolSynthesizer(db)
    try:
        results = synthesizer.sandbox_test_tool(
            project_id, tool_id, request.test_cases
        )
        return results
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/projects/{project_id}/tools/{tool_id}/security-check")
async def security_check_tool(
    project_id: str,
    tool_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Validate tool security."""
    synthesizer = ToolSynthesizer(db)
    try:
        result = synthesizer.validate_tool_security(project_id, tool_id)
        return result
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/projects/{project_id}/tools/{tool_id}/approve", response_model=ToolDefinitionResponse)
async def approve_tool(
    project_id: str,
    tool_id: str,
    approved_by: str = Query(...),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Approve a tool."""
    synthesizer = ToolSynthesizer(db)
    try:
        tool = synthesizer.approve_tool(project_id, tool_id, approved_by)
        return tool
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/projects/{project_id}/tools/{tool_id}/activate", response_model=ToolDefinitionResponse)
async def activate_tool(
    project_id: str,
    tool_id: str,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Activate a tool."""
    synthesizer = ToolSynthesizer(db)
    try:
        tool = synthesizer.activate_tool(project_id, tool_id)
        return tool
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/projects/{project_id}/tools/{tool_id}/disable", response_model=ToolDefinitionResponse)
async def disable_tool(
    project_id: str,
    tool_id: str,
    reason: str = Query(...),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Disable a tool."""
    synthesizer = ToolSynthesizer(db)
    try:
        tool = synthesizer.disable_tool(project_id, tool_id, reason)
        return tool
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ── Improvement Cycle Endpoints ─────────────────────────────────────────────


@router.post("/projects/{project_id}/improvement-cycles", response_model=ImprovementCycleResponse)
async def create_improvement_cycle(
    project_id: str,
    request: ImprovementCycleRequest,
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Create an improvement cycle."""
    manager = PromptManager(db)
    cycle = manager.create_improvement_cycle(
        project_id,
        request.improvement_type,
        request.target_id,
        request.target_type,
        request.baseline_version_id,
        request.candidate_version_id,
    )
    return cycle


@router.get("/projects/{project_id}/improvement-cycles", response_model=list[ImprovementCycleResponse])
async def get_improvement_cycles(
    project_id: str,
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get improvement cycles."""
    query = select(ImprovementCycle).where(ImprovementCycle.project_id == project_id)
    if status:
        query = query.where(ImprovementCycle.status == status)
    cycles = list(db.execute(query.order_by(ImprovementCycle.created_at.desc())).scalars().all())
    return cycles


# ── Learning Effectiveness Endpoints ────────────────────────────────────────


@router.get("/projects/{project_id}/effectiveness", response_model=list[LearningEffectivenessResponse])
async def get_learning_effectiveness(
    project_id: str,
    measurement_type: Optional[str] = Query(None),
    db: Session = Depends(get_db_session),
    user=Depends(get_current_identity),
):
    """Get learning effectiveness measurements."""
    query = select(LearningEffectiveness).where(
        LearningEffectiveness.project_id == project_id
    )
    if measurement_type:
        query = query.where(LearningEffectiveness.measurement_type == measurement_type)
    measurements = list(db.execute(query.order_by(LearningEffectiveness.measured_at.desc())).scalars().all())
    return measurements

"""Stage 15.1 — portfolio-wide intelligence routes.

Read-only cross-project capability profiles derived from existing
project data. Project isolation is enforced through the same owner
scoping as the project APIs.
"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.dependencies import (
    AuthIdentity,
    get_current_identity,
    get_db_session,
    get_project_service,
)
from app.core.errors import NotFoundError
from app.database.models import Project
from app.services.portfolio import PortfolioService
from app.services.portfolio_governance import (
    PortfolioGovernanceError,
    PortfolioGovernanceService,
)
from app.services.project import ProjectService

router = APIRouter()


class PolicyUpdate(BaseModel):
    enabled: bool = False
    share_kinds: list[str] = []


class KnowledgePublish(BaseModel):
    kind: str
    title: str
    summary: str
    payload: dict | None = None


def _project(
    project_id_or_slug: str,
    identity: AuthIdentity,
    project_service: ProjectService,
) -> Project:
    project = project_service.get_project(
        project_id_or_slug, owner=identity.owner
    )
    if not project:
        raise NotFoundError("Project not found")
    return project


@router.get(
    "/portfolio/overview",
    summary="Portfolio overview of project capability profiles",
)
def portfolio_overview(
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    service = PortfolioService(session)
    return service.overview(owner=identity.owner)


@router.get(
    "/portfolio/projects/{project_id_or_slug}/capabilities",
    summary="Full capability profile for one project",
)
def project_capabilities(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return PortfolioService(session).project_profile(project)


# ── Stage 15.2: sharing policies, sanitized knowledge, audit ─────────────


def _gov(session: Session) -> PortfolioGovernanceService:
    return PortfolioGovernanceService(session)


def _gov_error(exc: PortfolioGovernanceError):
    from fastapi import HTTPException

    status = 404 if exc.code == "not_found" else 422
    raise HTTPException(status_code=status, detail={"code": exc.code, "message": exc.message})


@router.get("/portfolio/projects/{project_id_or_slug}/policy")
def get_share_policy(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _gov(session).get_policy(project, actor=identity.owner)


@router.put("/portfolio/projects/{project_id_or_slug}/policy")
def set_share_policy(
    project_id_or_slug: str,
    body: PolicyUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    try:
        result = _gov(session).set_policy(
            project,
            enabled=body.enabled,
            share_kinds=body.share_kinds,
            actor=identity.owner,
        )
        session.commit()
        return result
    except PortfolioGovernanceError as exc:
        session.rollback()
        _gov_error(exc)


@router.post("/portfolio/projects/{project_id_or_slug}/knowledge",
             status_code=201)
def publish_knowledge(
    project_id_or_slug: str,
    body: KnowledgePublish,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    try:
        result = _gov(session).publish_knowledge(
            project,
            kind=body.kind,
            title=body.title,
            summary=body.summary,
            payload=body.payload,
            actor=identity.owner,
        )
        session.commit()
        return result
    except PortfolioGovernanceError as exc:
        session.rollback()
        _gov_error(exc)


@router.get("/portfolio/projects/{project_id_or_slug}/knowledge")
def own_knowledge(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _gov(session).own_knowledge(project, actor=identity.owner)


@router.delete("/portfolio/knowledge/{item_id}")
def revoke_knowledge(
    item_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    # resolve the owning project through owner-scoped lookup
    from app.database.models import PortfolioSharedKnowledge

    item = session.get(PortfolioSharedKnowledge, item_id)
    if item is None:
        raise NotFoundError("Knowledge item not found")
    project = _project(item.project_id, identity, project_service)
    try:
        result = _gov(session).revoke_knowledge(
            item_id, project, actor=identity.owner
        )
        session.commit()
        return result
    except PortfolioGovernanceError as exc:
        session.rollback()
        _gov_error(exc)


@router.get("/portfolio/knowledge")
def shared_knowledge_feed(
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    return _gov(session).shared_feed(actor_owner=identity.owner)


@router.get("/portfolio/projects/{project_id_or_slug}/audit")
def audit_trail(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _gov(session).audit_trail(project, actor=identity.owner)


# ── Stage 15.3: universal knowledge extraction & discovery ───────────────


class KnowledgeStatusUpdate(BaseModel):
    status: str
    reason: str | None = None


class ExtractRequest(BaseModel):
    use_llm: bool = False


def _knowledge(session: Session):
    from app.services.knowledge import KnowledgeService

    return KnowledgeService(session)


@router.post("/portfolio/projects/{project_id_or_slug}/knowledge-items/extract")
def extract_knowledge(
    project_id_or_slug: str,
    body: ExtractRequest | None = None,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    stats = _knowledge(session).extract_project(
        project, use_llm=bool(body and body.use_llm)
    )
    session.commit()
    return stats


@router.get("/portfolio/projects/{project_id_or_slug}/knowledge-items")
def own_knowledge_items(
    project_id_or_slug: str,
    status: str | None = None,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _knowledge(session).own_items(project, status=status)


@router.get("/portfolio/knowledge-items")
def discover_knowledge(
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    # discovery is relative to the caller's own projects; use the first
    # owned project as context — validated items exclude the source anyway
    from sqlalchemy import select

    from app.database.models import Project

    project = session.scalar(
        select(Project).where(Project.owner == identity.owner).limit(1)
    )
    if project is None:
        return {"items": [], "total": 0}
    result = _knowledge(session).discover(
        project, actor_owner=identity.owner
    )
    session.commit()
    return result


@router.post("/portfolio/projects/{project_id_or_slug}/knowledge-items/{item_id}/status")
def set_knowledge_status(
    project_id_or_slug: str,
    item_id: str,
    body: KnowledgeStatusUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    try:
        result = _knowledge(session).set_status(
            item_id, project,
            status=body.status, actor=identity.owner, reason=body.reason,
        )
        session.commit()
        return result
    except PortfolioGovernanceError as exc:
        session.rollback()
        _gov_error(exc)


# ── Stage 15.4: cross-product pattern recognition ────────────────────────


class PatternStatusUpdate(BaseModel):
    status: str
    reason: str | None = None


def _patterns(session: Session):
    from app.services.patterns import PatternService

    return PatternService(session)


@router.post("/portfolio/patterns/analyze")
def analyze_patterns(
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    stats = _patterns(session).analyze(owner=identity.owner)
    session.commit()
    return stats


@router.get("/portfolio/patterns")
def list_patterns(
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    return _patterns(session).list_patterns(owner=identity.owner)


@router.get("/portfolio/patterns/{pattern_id}")
def get_pattern(
    pattern_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    try:
        return _patterns(session).get_pattern(pattern_id)
    except PortfolioGovernanceError as exc:
        _gov_error(exc)


@router.post("/portfolio/patterns/{pattern_id}/status")
def set_pattern_status(
    pattern_id: str,
    body: PatternStatusUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    try:
        result = _patterns(session).set_status(
            pattern_id, status=body.status, actor=identity.owner,
            reason=body.reason,
        )
        session.commit()
        return result
    except PortfolioGovernanceError as exc:
        session.rollback()
        _gov_error(exc)


# ── Stage 15.5: intelligent strategy transfer ────────────────────────────


class TransferAnalyze(BaseModel):
    source_project_id: str


class TransferStatusUpdate(BaseModel):
    status: str
    reason: str | None = None


def _transfer(session: Session):
    from app.services.strategy_transfer import TransferService

    return TransferService(session)


@router.post("/portfolio/projects/{project_id_or_slug}/transfers/analyze")
def analyze_transfer(
    project_id_or_slug: str,
    body: TransferAnalyze,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    dst = _project(project_id_or_slug, identity, project_service)
    src = _project(body.source_project_id, identity, project_service)
    try:
        result = _transfer(session).analyze(src, dst, actor=identity.owner)
        session.commit()
        return result
    except PortfolioGovernanceError as exc:
        session.rollback()
        _gov_error(exc)


@router.get("/portfolio/projects/{project_id_or_slug}/transfers")
def list_transfers(
    project_id_or_slug: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id_or_slug, identity, project_service)
    return _transfer(session).list_for_project(project)


@router.get("/portfolio/transfers/{transfer_id}")
def get_transfer(
    transfer_id: str,
    project_id: str,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id, identity, project_service)
    try:
        return _transfer(session).get(transfer_id, project)
    except PortfolioGovernanceError as exc:
        _gov_error(exc)


@router.post("/portfolio/transfers/{transfer_id}/status")
def set_transfer_status(
    transfer_id: str,
    project_id: str,
    body: TransferStatusUpdate,
    identity: AuthIdentity = Depends(get_current_identity),
    project_service: ProjectService = Depends(get_project_service),
    session: Session = Depends(get_db_session),
):
    project = _project(project_id, identity, project_service)
    try:
        result = _transfer(session).set_status(
            transfer_id, project, status=body.status,
            actor=identity.owner, reason=body.reason,
        )
        session.commit()
        return result
    except PortfolioGovernanceError as exc:
        session.rollback()
        _gov_error(exc)


# ── Stage 15.6: portfolio intelligence & resource optimization ───────────


def _intel(session: Session):
    from app.services.portfolio_intel import PortfolioIntelService

    return PortfolioIntelService(session)


@router.get("/portfolio/intel/assessment")
def portfolio_assessment(
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    return _intel(session).assess(owner=identity.owner)


@router.get("/portfolio/intel/recommendations")
def portfolio_recommendations(
    identity: AuthIdentity = Depends(get_current_identity),
    session: Session = Depends(get_db_session),
):
    return _intel(session).recommend(owner=identity.owner)

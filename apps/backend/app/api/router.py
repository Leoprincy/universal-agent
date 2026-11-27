from fastapi import APIRouter

from app.api.routes import (
    campaigns,
    growth,
    loops,
    crm,
    experiments,
    health,
    intelligence,
    prospecting,
    integrations,
    jobs,
    ops,
    learnings,
    opportunities,
    opp_discovery,
    projects,
    research,
    strategies,
    system,
)

api_router = APIRouter()
api_router.include_router(
    campaigns.router,
    prefix="/projects/{project_id_or_slug}",
    tags=["campaigns"],
)
api_router.include_router(
    loops.router,
    tags=["growth-loops"],
)
api_router.include_router(
    growth.router,
    tags=["growth-intelligence"],
)
api_router.include_router(health.router, tags=["health"])
api_router.include_router(system.router, tags=["system"])
api_router.include_router(ops.router, tags=["ops"])
api_router.include_router(projects.router, prefix="/projects", tags=["projects"])
api_router.include_router(
    research.router,
    prefix="/projects/{project_id_or_slug}/research",
    tags=["research"],
)
api_router.include_router(
    opportunities.router,
    prefix="/projects/{project_id_or_slug}/opportunities",
    tags=["opportunities"],
)
api_router.include_router(
    opp_discovery.router,
    prefix="/projects/{project_id_or_slug}",
    tags=["opportunity-discovery"],
)
api_router.include_router(
    strategies.router,
    prefix="/projects/{project_id_or_slug}/strategies",
    tags=["strategies"],
)
api_router.include_router(
    experiments.router,
    prefix="/projects/{project_id_or_slug}/strategies",
    tags=["experiments"],
)
api_router.include_router(
    integrations.router,
    prefix="/projects/{project_id_or_slug}/integrations",
    tags=["integrations"],
)
api_router.include_router(
    learnings.router,
    prefix="/projects/{project_id_or_slug}/learnings",
    tags=["learnings"],
)
api_router.include_router(
    jobs.router,
    prefix="/projects/{project_id_or_slug}/jobs",
    tags=["jobs"],
)
api_router.include_router(
    intelligence.router,
    prefix="/projects/{project_id_or_slug}/intelligence",
    tags=["intelligence"],
)
api_router.include_router(
    prospecting.router,
    prefix="/projects/{project_id_or_slug}/prospecting",
    tags=["prospecting"],
)
api_router.include_router(
    crm.router,
    prefix="/projects/{project_id_or_slug}/crm",
    tags=["crm"],
)

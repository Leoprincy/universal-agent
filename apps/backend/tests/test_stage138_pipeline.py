"""Stage 13.8 unified opportunity-intelligence pipeline tests."""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="no test db")

from app.database.models import (
    DecisionRun,
    IntelligencePipelineRun,
    Project,
)


@pytest.fixture
def session():
    eng = create_engine(TEST_DB)
    S = sessionmaker(bind=eng)
    s = S(); yield s; s.close(); eng.dispose()


@pytest.fixture
def project(session):
    p = Project(name="s138-" + uuid.uuid4().hex[:8],
                slug="s138-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p); session.commit(); session.refresh(p)
    yield p


def _sf(session):
    return sessionmaker(bind=session.get_bind())


def _settings():
    # Tests must never hit a real provider — pin the deterministic mock
    # regardless of the developer's .env (local-first default is ollama).
    from app.core.config import Settings
    return Settings(_env_file=None, environment="test", api_key="k",
                    model_provider="mock")


def _run(session, project_id, parameters=None, status="pending",
         job_id=None):
    r = IntelligencePipelineRun(
        id=str(uuid.uuid4()), project_id=project_id, status=status,
        parameters_json=parameters, created_by="test", job_id=job_id)
    session.add(r); session.commit()
    return r


def _pipeline(session, run_id, job_id=None):
    from app.intelligence.pipeline import run_pipeline
    return asyncio.run(run_pipeline(
        _sf(session), _settings(), run_id, job_id=job_id))


def _steps(run):
    session_expired = run
    return {s["key"]: s for s in (session_expired.steps_json or [])}


def test_full_pipeline_completes_with_step_records(session, project):
    run = _run(session, project.id)
    res = _pipeline(session, run.id)
    assert res["status"] in ("completed", "partially_completed")
    session.expire_all()
    run = session.get(IntelligencePipelineRun, run.id)
    assert run.status == res["status"]
    steps = _steps(run)
    # all 9 steps present
    for key in ("discovery", "indirect_discovery", "constraints",
                "pathways", "validation", "feasibility", "decisions",
                "learning", "monitoring"):
        assert key in steps, key
    # engine steps produced real sub-runs in this project
    sub_runs = [s for s in steps.values() if s.get("run_id")]
    assert len(sub_runs) == 7
    # every engine sub-run belongs to the same project
    from app.database.models import DecisionRun
    dr = session.scalars(select(DecisionRun).where(
        DecisionRun.project_id == project.id)).all()
    assert dr, "decisions sub-run missing"
    # learning + monitoring produced stats
    assert steps["learning"]["stats"] is not None
    assert "reassessment_candidates" in (steps["monitoring"]["stats"] or {})


def test_pipeline_step_subset_and_skip(session, project):
    run = _run(session, project.id,
               parameters={"steps": ["decisions", "learning",
                                     "monitoring"]})
    res = _pipeline(session, run.id)
    session.expire_all()
    steps = _steps(session.get(IntelligencePipelineRun, run.id))
    assert steps["decisions"]["status"] == "completed"
    assert steps["learning"]["status"] == "completed"
    assert steps["monitoring"]["status"] == "completed"
    for key in ("discovery", "indirect_discovery", "constraints",
                "pathways", "validation", "feasibility"):
        assert steps[key]["status"] == "skipped"
        assert steps[key]["run_id"] is None


def test_pipeline_unknown_step_fails(session, project):
    run = _run(session, project.id, parameters={"steps": ["bogus"]})
    res = _pipeline(session, run.id)
    assert res["status"] == "failed"
    assert "unknown steps" in (res.get("error") or "")


def test_pipeline_idempotent_no_duplicate_subruns(session, project):
    run = _run(session, project.id,
               parameters={"steps": ["decisions", "learning"]})
    _pipeline(session, run.id)
    before = session.scalar(select(func.count()).select_from(
        DecisionRun).where(DecisionRun.project_id == project.id))
    res2 = _pipeline(session, run.id)  # terminal → early return
    session.expire_all()
    after = session.scalar(select(func.count()).select_from(
        DecisionRun).where(DecisionRun.project_id == project.id))
    assert before == after
    assert res2["status"] in ("completed", "partially_completed")


def test_pipeline_resume_adopts_completed_subrun(session, project):
    """A step whose sub-run already completed is adopted, not re-run."""
    run = _run(session, project.id,
               parameters={"steps": ["decisions", "learning"]})
    _pipeline(session, run.id)
    # fabricate a crashed attempt: reset step statuses to pending but keep
    # the completed sub-run id — resume must adopt it.
    session.expire_all()
    r = session.get(IntelligencePipelineRun, run.id)
    steps = [dict(s) for s in r.steps_json]
    for s in steps:
        if s["key"] == "decisions":
            s["status"] = "pending"
            s["sub_status"] = None
            s["stats"] = None
            s["finished_at"] = None
        if s["key"] == "learning":
            s["status"] = "pending"
    r.status = "running"
    r.steps_json = steps
    session.commit()
    before = session.scalar(select(func.count()).select_from(
        DecisionRun).where(DecisionRun.project_id == project.id))
    _pipeline(session, run.id)
    session.expire_all()
    after = session.scalar(select(func.count()).select_from(
        DecisionRun).where(DecisionRun.project_id == project.id))
    assert before == after  # adopted, no new sub-run
    steps = _steps(session.get(IntelligencePipelineRun, run.id))
    assert steps["decisions"]["status"] == "completed"


def test_pipeline_failed_step_reported_not_silent(session, project,
                                                   monkeypatch):
    import app.intelligence.opp_discovery as od

    async def boom(sf, settings, run_id):
        raise RuntimeError("simulated engine crash")

    monkeypatch.setattr(od, "run_opportunity_discovery", boom)
    run = _run(session, project.id,
               parameters={"steps": ["discovery", "learning"]})
    res = _pipeline(session, run.id)
    assert res["status"] == "partially_completed"
    session.expire_all()
    steps = _steps(session.get(IntelligencePipelineRun, run.id))
    assert steps["discovery"]["status"] == "failed"
    assert "simulated engine crash" in steps["discovery"]["error"]
    assert steps["learning"]["status"] == "completed"


def test_pipeline_cancel_before_start(session, project):
    run = _run(session, project.id, status="cancelled")
    res = _pipeline(session, run.id)
    assert res["status"] == "cancelled"


def test_pipeline_cancel_mid_run_skips_remaining(session, project,
                                                 monkeypatch):
    """Cancelling between steps stops later steps."""
    import app.intelligence.opp_discovery as od
    from app.intelligence import pipeline as pl

    real = od.run_opportunity_discovery
    calls = {"n": 0}

    async def spy(sf, settings, run_id):
        calls["n"] += 1
        # cancel the pipeline run after the first engine step
        with sf() as s:
            r = s.get(IntelligencePipelineRun, PIPELINE_ID[0])
            r.status = "cancelled"
            s.commit()
        return await real(sf, settings, run_id)

    PIPELINE_ID = [None]
    run = _run(session, project.id,
               parameters={"steps": ["discovery", "indirect_discovery",
                                     "learning"]})
    PIPELINE_ID[0] = run.id
    monkeypatch.setattr(od, "run_opportunity_discovery", spy)
    res = _pipeline(session, run.id)
    assert res["status"] == "cancelled"
    session.expire_all()
    steps = _steps(session.get(IntelligencePipelineRun, run.id))
    assert steps["discovery"]["status"] == "completed"
    assert steps["indirect_discovery"]["status"] == "skipped"
    assert steps["learning"]["status"] == "skipped"


def test_pipeline_job_cancel_flag_stops_remaining_steps(session, project):
    """A cooperative job cancel (Job.cancel_requested_at) is honoured
    between steps even though engine work is synchronous — regression
    test for the live defect where a cancelled job still produced a
    'completed' pipeline run."""
    from app.database.models import Job

    jid = "job-" + uuid.uuid4().hex[:12]
    job = Job(id=jid, project_id=project.id,
              job_type="intelligence_pipeline.run", status="running",
              payload_json={}, idempotency_key=jid,
              created_by="t",
              cancel_requested_at=datetime.now(timezone.utc))
    session.add(job)
    run = _run(session, project.id, job_id=jid,
               parameters={"steps": ["discovery", "indirect_discovery",
                                     "learning"]})
    res = _pipeline(session, run.id, job_id=jid)
    assert res["status"] == "cancelled"
    session.expire_all()
    r = session.get(IntelligencePipelineRun, run.id)
    assert r.status == "cancelled"
    steps = {s["key"]: s for s in r.steps_json}
    # cancel was already requested before step 1 → nothing executed
    assert all(s["status"] == "skipped" for s in steps.values())


def test_pipeline_subruns_scoped_to_project(session, project):
    other = Project(name="s138o-" + uuid.uuid4().hex[:8],
                    slug="s138o-" + uuid.uuid4().hex[:8], owner="test")
    session.add(other); session.commit()
    run_a = _run(session, project.id,
                 parameters={"steps": ["decisions"]})
    run_b = _run(session, other.id,
                 parameters={"steps": ["decisions"]})
    _pipeline(session, run_a.id)
    _pipeline(session, run_b.id)
    session.expire_all()
    from app.database.models import DecisionRun
    da = session.scalars(select(DecisionRun).where(
        DecisionRun.project_id == project.id)).all()
    db = session.scalars(select(DecisionRun).where(
        DecisionRun.project_id == other.id)).all()
    assert len(da) == 1 and len(db) == 1
    assert da[0].project_id == project.id
    assert db[0].project_id == other.id


def test_pipeline_learning_reports_real_experiments_only(session,
                                                          project):
    run = _run(session, project.id,
               parameters={"steps": ["learning", "monitoring"]})
    _pipeline(session, run.id)
    session.expire_all()
    steps = _steps(session.get(IntelligencePipelineRun, run.id))
    stats = steps["learning"]["stats"]
    assert stats["experiments_linked"] == 0
    assert stats["completed_experiments"] == 0
    assert "draft" in stats["note"] or "No executed" in stats["note"]


def test_pipeline_monitoring_detects_second_run_delta(session, project):
    run1 = _run(session, project.id,
                parameters={"steps": ["monitoring"]})
    _pipeline(session, run1.id)
    # second run should see the first as previous
    run2 = _run(session, project.id,
                parameters={"steps": ["monitoring"]})
    _pipeline(session, run2.id)
    session.expire_all()
    steps = _steps(session.get(IntelligencePipelineRun, run2.id))
    stats = steps["monitoring"]["stats"]
    assert stats["since_pipeline_run"] == run1.id


def test_mark_pipeline_cancelled_preserves_completed(session, project):
    """Job-level cancel mid-run: completed steps kept, rest skipped,
    in-flight sub-run cancelled."""
    from app.intelligence.pipeline import mark_pipeline_cancelled
    from app.database.models import DecisionRun

    # real sub-run to act as the in-flight engine run
    sub = DecisionRun(id=str(uuid.uuid4()), project_id=project.id,
                      status="running", created_by="test")
    session.add(sub)
    run = _run(session, project.id)
    run.status = "running"
    run.steps_json = [
        {"key": "discovery", "label": "d", "kind": "engine",
         "status": "completed", "run_id": "x"},
        {"key": "decisions", "label": "dec", "kind": "engine",
         "status": "running", "run_id": sub.id},
        {"key": "learning", "label": "l", "kind": "internal",
         "status": "pending", "run_id": None},
    ]
    session.commit()
    assert mark_pipeline_cancelled(session, run.id) is True
    session.expire_all()
    r = session.get(IntelligencePipelineRun, run.id)
    assert r.status == "cancelled"
    steps = {s["key"]: s for s in r.steps_json}
    assert steps["discovery"]["status"] == "completed"
    assert steps["decisions"]["status"] == "skipped"
    assert steps["learning"]["status"] == "skipped"
    session.expire_all()
    assert session.get(DecisionRun, sub.id).status == "cancelled"
    # terminal run is not re-cancelled
    assert mark_pipeline_cancelled(session, run.id) is False


def test_sync_terminal_job_cancels_stage13_run(session, project):
    """Worker job cancel/fail propagates to linked Stage 13.x run rows."""
    from app.intelligence.service import sync_run_for_terminal_job
    from app.database.models import Job

    jid1 = "job-" + uuid.uuid4().hex[:12]
    jid2 = "job-" + uuid.uuid4().hex[:12]
    dr = DecisionRun(id=str(uuid.uuid4()), project_id=project.id,
                     job_id=jid1, status="running", created_by="t")
    pr = IntelligencePipelineRun(
        id=str(uuid.uuid4()), project_id=project.id, job_id=jid2,
        status="running", created_by="t",
        steps_json=[{"key": "decisions", "status": "running",
                     "run_id": None}])
    session.add_all([dr, pr]); session.commit()

    job = Job(id=jid1, project_id=project.id,
              job_type="decision.run", status="cancelled",
              payload_json={}, idempotency_key=jid1,
              created_by="t")
    sync_run_for_terminal_job(session, job)
    session.commit()
    session.expire_all()
    assert session.get(DecisionRun, dr.id).status == "cancelled"

    job2 = Job(id=jid2, project_id=project.id,
               job_type="intelligence_pipeline.run", status="cancelled",
               payload_json={}, idempotency_key=jid2, created_by="t")
    sync_run_for_terminal_job(session, job2)
    session.commit()
    session.expire_all()
    r = session.get(IntelligencePipelineRun, pr.id)
    assert r.status == "cancelled"
    assert r.steps_json[0]["status"] == "skipped"


def test_pipeline_kill_switch_blocks_handler(session, project,
                                             monkeypatch):
    """growth_disabled must stop the pipeline job (Stage 12 boundary)."""
    from app.workers.handlers import PermanentJobError, get_handler
    import app.intelligence.handlers  # noqa: F401 — registers handlers

    project.metadata_json = {"growth_loop_disabled": True}
    session.commit()
    run = _run(session, project.id)

    entry = get_handler("intelligence_pipeline.run")
    assert entry is not None
    handler, _model = entry

    import types
    ctx = types.SimpleNamespace(
        job_id="j", project_id=project.id,
        job_type="intelligence_pipeline.run", attempt=1,
        session=session)

    with pytest.raises(PermanentJobError, match="growth_disabled"):
        asyncio.run(handler({"pipeline_run_id": run.id}, ctx))

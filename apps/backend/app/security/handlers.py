"""Stage 14.1 job handlers — security assessment execution gate.

No real scanning happens in this substage: the handler's job is to prove
the authorization gate holds end-to-end through the Stage 12 worker —
re-validate scope/policy at execution time (state may have changed since
the request), honour kill switches and cooperative cancellation, and
record the outcome. A future scan engine plugs in behind the same gate.
"""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.database.models import SecurityAssessment
from app.security import service as sec
from app.workers.handlers import JobContext, PermanentJobError, register_handler


class SecurityAssessmentPayload(BaseModel):
    assessment_id: str = Field(min_length=1, max_length=36)


async def security_assessment_handler(
    payload: dict[str, Any], ctx: JobContext
) -> dict:
    data = SecurityAssessmentPayload.model_validate(payload)
    session = ctx.session
    assessment = session.get(SecurityAssessment, data.assessment_id)
    if assessment is None or assessment.project_id != ctx.project_id:
        raise PermanentJobError("assessment not found in project")
    if assessment.status in ("completed", "failed", "cancelled",
                             "blocked"):
        # Idempotent: terminal assessments are never re-executed.
        return {"assessment_id": assessment.id,
                "status": assessment.status}

    # Kill switch — checked again at execution, not just at request time.
    dis = sec.security_disabled(session, ctx.project_id)
    if dis:
        raise PermanentJobError(f"security_disabled:{dis}")

    # Cooperative cancel requested while queued?
    if assessment.cancel_requested_at is not None:
        assessment.status = "cancelled"
        from datetime import datetime, timezone
        assessment.finished_at = datetime.now(timezone.utc)
        session.commit()
        return {"assessment_id": assessment.id, "status": "cancelled"}

    # Re-validate authorization at execution time — scope may have been
    # revoked, expired or suspended after the request was accepted.
    targets = [t for t in (assessment.target or "").split(";") if t]
    decision = sec.evaluate_assessment(
        session, ctx.project_id, scope_id=assessment.scope_id,
        assessment_type=assessment.assessment_type, targets=targets,
        actor=ctx.job_id or "worker")
    assessment.policy_decision_json = decision
    if not decision["allowed"]:
        assessment.status = "blocked"
        assessment.error = f"execution-time policy rejection: {decision['reason']}"
        assessment.finished_at = sec._now()
        sec.record_audit(
            session, ctx.project_id, "assessment_blocked", "worker",
            scope_id=assessment.scope_id, assessment_id=assessment.id,
            details={"phase": "execution", "reason": decision["reason"],
                     "checks": decision["checks"]})
        session.commit()
        return {"assessment_id": assessment.id, "status": "blocked",
                "reason": decision["reason"]}

    # Authorized — mark running. No scan engine exists yet; the result is
    # an honest authorization-verification record, not fabricated findings.
    from datetime import datetime, timezone
    assessment.status = "running"
    assessment.started_at = datetime.now(timezone.utc)
    session.commit()

    # Yield once so a cancel requested right now is observed before the
    # (future) expensive work begins.
    await asyncio.sleep(0)
    session.expire_all()
    assessment = session.get(SecurityAssessment, data.assessment_id)
    if assessment.cancel_requested_at is not None:
        assessment.status = "cancelled"
        assessment.finished_at = datetime.now(timezone.utc)
        session.commit()
        return {"assessment_id": assessment.id, "status": "cancelled"}

    assessment.status = "completed"
    assessment.finished_at = datetime.now(timezone.utc)
    assessment.result_json = {
        "note": ("Authorization verified; no scan engine is implemented "
                 "in Stage 14.1 — no targets were probed."),
        "assessment_type": assessment.assessment_type,
        "targets": targets,
        "scope_id": assessment.scope_id,
    }
    sec.record_audit(
        session, ctx.project_id, "assessment_completed", "worker",
        scope_id=assessment.scope_id, assessment_id=assessment.id,
        details={"assessment_type": assessment.assessment_type,
                 "targets": targets})
    session.commit()
    return {"assessment_id": assessment.id, "status": "completed"}


register_handler(
    "security.assessment.run",
    security_assessment_handler,
    payload_model=SecurityAssessmentPayload,
)

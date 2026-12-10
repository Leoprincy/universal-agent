"""Deterministic execution metrics derived from existing job records.

No new tables — metrics are computed on-demand from Job, JobEvent, and
related run records. Distinguishes unavailable metrics from zero values.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import Job, JobEvent


@dataclass(frozen=True)
class ExecutionMetrics:
    """Derived metrics for a single job execution."""
    job_id: str
    job_type: str
    status: str
    duration_ms: Optional[int]
    attempt_count: int
    max_attempts: int
    retry_count: int
    error_count: int
    was_cancelled: bool
    had_timeout: bool
    resources: dict[str, Any]


def _duration_ms(started_at: Optional[datetime], completed_at: Optional[datetime]) -> Optional[int]:
    """Calculate duration in milliseconds, or None if unavailable."""
    if started_at is None or completed_at is None:
        return None
    delta = completed_at - started_at
    return int(delta.total_seconds() * 1000)


def _count_events(session: Session, job_id: str, event_type: Optional[str] = None) -> int:
    """Count job events, optionally filtered by type."""
    q = select(func.count(JobEvent.id)).where(JobEvent.job_id == job_id)
    if event_type:
        q = q.where(JobEvent.event_type == event_type)
    return session.scalar(q) or 0


def compute_job_metrics(session: Session, job: Job) -> ExecutionMetrics:
    """Compute deterministic metrics for a job from existing records."""
    duration = _duration_ms(job.started_at, job.completed_at)

    # Count retries from attempt_count vs 1 (first attempt isn't a retry)
    retry_count = max(0, job.attempt_count - 1)

    # Count errors from job events
    error_count = _count_events(session, job.id, "error")
    timeout_count = _count_events(session, job.id, "timeout")

    # Determine cancellation
    was_cancelled = job.status == "cancelled" or job.cancel_requested_at is not None

    # Determine timeout
    had_timeout = timeout_count > 0 or (job.last_error and "timed out" in job.last_error.lower())

    # Resource consumption (from payload if available)
    resources = {}
    if job.payload_json:
        payload = job.payload_json
        if isinstance(payload, dict):
            # Extract known resource metrics if present
            for key in ("model_calls", "api_calls", "bytes_processed", "records_processed"):
                if key in payload:
                    resources[key] = payload[key]

    return ExecutionMetrics(
        job_id=job.id,
        job_type=job.job_type,
        status=job.status,
        duration_ms=duration,
        attempt_count=job.attempt_count,
        max_attempts=job.max_attempts,
        retry_count=retry_count,
        error_count=error_count,
        was_cancelled=was_cancelled,
        had_timeout=had_timeout,
        resources=resources,
    )


def compute_metrics_summary(session: Session, project_id: str, job_type: Optional[str] = None) -> dict[str, Any]:
    """Compute aggregate metrics for jobs in a project."""
    q = select(Job).where(Job.project_id == project_id)
    if job_type:
        q = q.where(Job.job_type == job_type)

    jobs = session.scalars(q).all()
    if not jobs:
        return {
            "total_jobs": 0,
            "by_status": {},
            "avg_duration_ms": None,
            "total_retries": 0,
            "total_errors": 0,
            "cancelled_count": 0,
            "timeout_count": 0,
        }

    durations = []
    by_status = {}
    total_retries = 0
    total_errors = 0
    cancelled_count = 0
    timeout_count = 0

    for job in jobs:
        metrics = compute_job_metrics(session, job)
        by_status[metrics.status] = by_status.get(metrics.status, 0) + 1
        if metrics.duration_ms is not None:
            durations.append(metrics.duration_ms)
        total_retries += metrics.retry_count
        total_errors += metrics.error_count
        if metrics.was_cancelled:
            cancelled_count += 1
        if metrics.had_timeout:
            timeout_count += 1

    return {
        "total_jobs": len(jobs),
        "by_status": by_status,
        "avg_duration_ms": sum(durations) / len(durations) if durations else None,
        "total_retries": total_retries,
        "total_errors": total_errors,
        "cancelled_count": cancelled_count,
        "timeout_count": timeout_count,
    }

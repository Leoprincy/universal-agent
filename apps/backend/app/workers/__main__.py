"""Worker process entry point: `python -m app.workers`.

Runs the job engine plus outbox publisher and scheduler in one asyncio
process. Configure via environment:
  UGA_DATABASE_URL, UGA_REDIS_URL, UGA_WORKER_CONCURRENCY,
  UGA_WORKER_JOB_TIMEOUT, UGA_WORKER_POLL_INTERVAL
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys

from app.core.config import get_settings
from app.database.connection import DatabaseConnection
from app.database.redis_connection import RedisConnection
from app.jobs.queue import RedisJobQueue, UnavailableJobQueue
from app.workers.engine import WorkerEngine
from app.workers.publisher import publish_pending
from app.workers.scheduler import scheduler_tick

# Register job handlers (Stage 6 intelligence.run among them).
import app.intelligence.handlers  # noqa: F401
import app.intelligence.growth_handlers  # noqa: F401
import app.prospecting.handlers
import app.campaigns.handlers  # noqa: F401
import app.security.handlers  # noqa: F401
import app.security.discovery_handlers  # noqa: F401
import app.security.vuln_handlers  # noqa: F401
import app.security.config_handlers  # noqa: F401
import app.security.threat_handlers  # noqa: F401
import app.security.risk_handlers  # noqa: F401
import app.security.monitor_handlers  # noqa: F401
import app.security.workflow_handlers  # noqa: F401
import app.orchestration_handlers  # noqa: F401
import app.outreach.handlers  # noqa: F401
import app.rag.handlers  # noqa: F401

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("uga.worker")


async def _amain() -> int:
    settings = get_settings()
    db = DatabaseConnection(
        settings.database_url.get_secret_value() if settings.database_url else None,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout,
    )
    if not db.configured:
        logger.error("UGA_DATABASE_URL is not configured; worker cannot start")
        return 2
    session_factory = db._session_factory

    redis = RedisConnection(
        settings.redis_url.get_secret_value() if settings.redis_url else None
    )
    client = redis.client if redis.configured else None
    if client is not None:
        queue = RedisJobQueue(client) if client is not None else UnavailableJobQueue()
    else:
        logger.warning("Redis not configured; queue operations will fail closed")
        queue = UnavailableJobQueue()

    async def publisher() -> int:
        return await publish_pending(session_factory, queue)

    async def scheduler() -> dict:
        result = await scheduler_tick(session_factory)
        # Record scheduler liveness only when this process actually ran the
        # tick — a locked-out contender must not masquerade as the scheduler.
        if client is not None and not result.get("locked_out"):
            import json
            from datetime import datetime, timezone
            payload = json.dumps({
                "worker_id": engine.worker_id,
                "last_tick_at": datetime.now(timezone.utc).isoformat(),
                "promoted": result.get("promoted", 0),
                "materialized": result.get("materialized", 0),
                "redispatched": result.get("redispatched", 0),
            })
            await client.hset("uga:scheduler", "tick", payload)
        return result

    async def heartbeat() -> None:
        if client is None:
            return
        import json
        from datetime import datetime, timezone
        payload = json.dumps({
            "worker_id": engine.worker_id,
            "last_seen": datetime.now(timezone.utc).isoformat(),
            "concurrency": engine.concurrency,
            "jobs_completed": engine.jobs_completed,
            "jobs_failed": engine.jobs_failed,
        })
        await client.hset("uga:workers", engine.worker_id, payload)

    engine = WorkerEngine(
        session_factory=session_factory,
        queue=queue,
        concurrency=int(os.getenv("UGA_WORKER_CONCURRENCY", "2")),
        job_timeout=int(os.getenv("UGA_WORKER_JOB_TIMEOUT", "300")),
        poll_interval=float(os.getenv("UGA_WORKER_POLL_INTERVAL", "2")),
        publisher=publisher,
        scheduler=scheduler,
        heartbeat=heartbeat,
    )

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, engine.stop)
        except (NotImplementedError, RuntimeError):
            pass  # Windows: rely on KeyboardInterrupt

    try:
        await engine.run()
    finally:
        await redis.close()
    return 0


def main() -> int:
    try:
        return asyncio.run(_amain())
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())

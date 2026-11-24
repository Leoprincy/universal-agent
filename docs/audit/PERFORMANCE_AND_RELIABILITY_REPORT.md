# Performance & Reliability Report

## Verified
- Health checks bounded (2.5s timeout per component); DB pool_pre_ping + timeouts; Redis fail-closed queue.
- Worker: configurable concurrency, job timeout (default 300s), lease heartbeat (lease/3), exponential backoff capped 300s, abandoned-lease recovery, outbox publisher + scheduler in maintenance loop.
- Transactions: row-lock claims (`FOR UPDATE`/`SKIP LOCKED`), idempotent job creation (unique key), outbox atomicity, savepoint dedup in scheduler.
- Shutdown: `engine.stop()` cancels loops; running job keeps lease → recovered later, never falsely completed (tested).
- Outages (isolated): Redis down → queue ops fail closed, worker loop survives; DB down → `_execute` raises inside loop, worker survives; recovery after return verified.

## Not verified / limitations
- No load testing; no p95 latency numbers; no memory profiling — small local deployment only.
- Worker/scheduler single process; no horizontal scaling tested (claims are DB-safe by design).
- `promote_due_pending`/`publish_pending` batch limits (100) fine at current scale.
- Exactly-once NOT claimed — at-least-once with idempotent-claim dedup (verified).

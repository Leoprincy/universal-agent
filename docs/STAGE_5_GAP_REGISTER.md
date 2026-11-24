# Stage 5 — Gap Register

| # | Area | Gap / limitation | Severity | Status | Evidence / resolution |
|---|------|------------------|----------|--------|----------------------|
| 1 | Process supervision | No containerized app services; API/worker run as host processes | Info | **Accepted** | Deliberate: no Dockerfile exists; compose is infra-only. Supervision documented (systemd/NSSM/pm2) in Deployment Guide. Revisit if multi-host deploy is needed. |
| 2 | Scheduler | Was: every worker ticked redundantly | Low | **Fixed** | `pg_try_advisory_xact_lock` single-owner guard; contenders return `locked_out`. Test: `test_scheduler_advisory_lock_single_owner` (real PG). |
| 3 | Scheduler lock impl | First implementation used session-level `pg_try_advisory_lock` — would leak across pool checkins | High (caught in review) | **Fixed before merge** | Switched to `pg_try_advisory_xact_lock` (auto-release on commit/rollback). |
| 4 | Health | No liveness/readiness split; `/health` mixed both | Medium | **Fixed** | `/health/live` added; `/health` documented as readiness. |
| 5 | Ops visibility | No scheduler status, no stale-queued count | Medium | **Fixed** | `uga:scheduler` heartbeat (only lock-holder writes); `scheduler` + `stale_queued_jobs` in `/ops/overview`. |
| 6 | Running-job cancel | `cancel` on running job returned ConflictError | Medium | **Fixed** | Cooperative `cancel_requested` flag (migration `c4e6a8b0d2f4`); worker cancels handler task; `running→cancelled` only when flag set; survives restarts. 6 new tests. |
| 7 | Cancellation edge | Handler blocked in uninterruptible sync work can't be killed mid-step | Low | **Documented** | Cooperative by design; asyncio cancellation is prompt for await points. No production handlers exist to exercise this further. |
| 8 | Cancel + terminal error | ~~If handler raises while cancel pending, job could end `failed`~~ | Low | **Fixed (audit)** | Independent audit found `_finish` ignored the flag — a cancel committing between handler end and finish could be overwritten by `completed`/`failed`/`pending`. `_finish` now checks `cancel_requested_at` under the row lock; pending cancel always wins. See `STAGE_5_VERIFICATION_AUDIT.md`. |
| 9 | Backup | No PITR/WAL archiving; RPO = manual backup interval | Medium | **Documented** | Procedure + verified restore; retention guidance; PITR out of scope at this scale. |
| 10 | Logging | No request correlation | Low | **Fixed** | `X-Request-ID` middleware + contextvar log filter. |
| 11 | Multi-API scaling | Pool multiplication must be managed manually | Info | **Documented** | Formula + defaults in Deployment Guide; no code change needed. |
| 12 | Public/multi-user auth | `VITE_API_KEY` model is single-operator only | High (standing) | **Restricted, unchanged** | Explicitly out of scope; server-side session/proxy design required for public deploy — future stage. Not silently converted. |
| 13 | Firefox E2E | OS policy blocks `firefox.exe` | Environment | **Carried (S3)** | Unchanged; rerun `E2E_BROWSERS=chromium,firefox,webkit` on an unrestricted host. |
| 14 | Worker cancel granularity | 1s poll interval for cancel flag | Info | **Accepted** | Bounded DB read per second per running job; negligible at this scale. |
| 15 | `__main__.py` coverage | Worker entrypoint at 33% coverage | Info | **Accepted** | Process-lifecycle code exercised via e2e shutdown tests, not unit tests; acceptable. |

No gap is classified as blocking. Items 7, 8, 14, 15 are documented
limitations with rationale; 12 and 13 are inherited restrictions carried
with evidence, not new defects.

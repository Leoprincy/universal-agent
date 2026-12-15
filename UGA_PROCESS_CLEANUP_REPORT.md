# UGA Runtime Process Cleanup Report

**Date:** 2026-12-13

## 1. Root causes found

**Port 8000 stale code:** PID 27776 was a `uvicorn --reload` *supervisor* process that was invisible to `tasklist`/`Get-Process` (different session/elevation — `Get-NetTCPConnection` showed the socket but no queryable process). Its multiprocessing child PID 15500 served requests with **pre-fix code**. Killing the child tree (15500, then 27776 via `Stop-Process`) freed the port. This explains every "fix not loaded" symptom in prior sessions — requests were hitting the stale child.

**"Duplicate" workers/API:** not duplicates. `.venv/Scripts/python.exe` is a launcher that spawns the base `Python311/python.exe` as a child:
- Worker: 8280 (launcher) → 3568 (interpreter) = **one** logical worker
- API: same pattern = **one** logical server
Earlier "two workers / two uvicorns" observations were these parent-child pairs.

## 2. Final process state

| Role | PIDs | Port | Notes |
|---|---|---|---|
| API | 34584 → 20696 | 127.0.0.1:8000 | single uvicorn, **no --reload**, latest source |
| Worker | 8280 → 3568 | — | single `app.workers`, `worker-b2f3bfc3` alive |
| Dashboard | 33476 | 0.0.0.0:5173 | Vite dev server |

Stale/duplicate killed: 27776, 15500 (port-8000 ghost tree), 25648/28184 (:8001 stale child), 14944/18216 (:8001 API — removed to keep exactly one API).

## 3. Verification

- `GET /api/v1/health` on :8000 → `healthy`, DB connected, Redis connected.
- Running code confirmed current: kill-switch fix live (below).
- Worker connectivity: `worker-b2f3bfc3` alive, heartbeat fresh, `jobs_completed` incrementing.

## 4. Real job execution (exactly once)

- Loop `d6b7d4d9` cycle 3 → decision `discover_prospects` → pending approval `c6cadd8e`.
- Kill switch ON → approve → `403 project_kill_switch`, audit stayed `('pending','blocked')` — **approval not consumed** (fix verified on :8000).
- Kill switch OFF → approve → `approved`, `queued`, job `ab733da9-d05c-4fcb-a96e-567b14a883d0` (`prospecting.run`).
- Worker executed it: **`status=completed`, `attempt_count=1`** — exactly once, no duplicates.

## 5. Test results

- Approval/kill-switch smoke: pass (pending preserved on block, queued on approve).
- Full backend suite (prior run this session): **1149 passed, 0 failed**.
- Loop/growth focused: 33 passed.

## 6. Preservation

No DB reset, no Redis flush, no source/config changes, no data deleted. Only stale OS processes terminated. Audit records, jobs, cycles, and killswitch state all preserved (killswitch left `disabled=false`).

## Remaining note

`:8001` is now free. If a `--reload` supervisor is ever needed again, ensure only one is started — the reload parent/child pair is what created the ghost-port confusion.

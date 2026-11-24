# Stage 3+4 — Unified Remediation Register

Purpose: track every unresolved gap from `STAGE_3_GAP_REGISTER.md` and
`STAGE_4_GAP_REGISTER.md` through remediation, with evidence. No gap was
silently dropped or downgraded.

Classification:
1. **Must fix before PASS** — correctness/security/usability blocker.
2. **Important quality improvement** — real improvement, residual scope documented.
3. **Environment-dependent limitation** — cannot be executed on this machine; exact reason recorded.
4. **Not applicable** — with evidence.

---

## Stage 3 gaps

| # | Original gap | Class | Status | Remediation / evidence |
|---|---|---|---|---|
| S3-1 | Firefox/WebKit E2E not run | 3 | **Partially closed** | WebKit: full suite executed — all specs pass. Firefox: `browserType.launch: spawn UNKNOWN` — `firefox.exe` is blocked by an OS application-control policy on this machine (Device Guard/AppLocker class). Verified with `npx playwright install firefox` (binaries present at `ms-playwright/firefox-1572`) and direct launch attempt; failure is `spawn UNKNOWN`, not a test defect. API-level tests under the firefox project pass (they don't launch the browser). Re-run `E2E_BROWSERS=chromium,firefox,webkit npm run test:e2e` on an unrestricted machine. |
| S3-2 | No automated accessibility scan | 1 | **Closed** | `@axe-core/playwright` added; `e2e/a11y.spec.ts` scans all 10 consoles (Admin, Projects, Research Vault, Opportunities, Strategy & Goals, Experiments, Learnings, Jobs, Integrations, Agent Activity) on Chromium + WebKit. Real violations found and fixed: muted-text contrast (5 hex tokens raised to ≥4.5:1), `select-name` on 12 unlabeled `<select>` elements, `label-content-name-mismatch` on nav buttons and project cards, `aria-required-children` on the status tablist, nested-interactive project cards, white-on-`sky-600` buttons (→ `sky-700`/`sky-800`). Keyboard focus/activation test added. **0 serious/critical violations on all pages, both engines.** |
| S3-3 | Mobile/responsive layout untested | 1 | **Closed** | `e2e/responsive.spec.ts` tests 375/768/1440px: no horizontal overflow, nav reachable/clickable. Real defects fixed: mobile nav row overflowed 122px (10 icon buttons) → `.primary-nav` now scrolls horizontally ≤620px; Integrations header/table overflowed 99px at 375px → `flex-wrap` + `overflow-x-auto` + `max-w-52` on project picker; health pill intentionally icon-only ≤620px (assertion made viewport-aware). Passes on Chromium + WebKit. |
| S3-4 | Frontend unit coverage 16% stmts | 2 | **Improved, residual documented** | Coverage now **25.2% stmts / 22.1% branch / 18.5% funcs / 27.1% lines** (31 tests, 8 files). New component tests: `StrategyCanvas` (5), `LearningsConsole` (4), `ResearchVault` (4), `OpportunitiesBoard` (4), plus existing api/App/JobsConsole/IntegrationsConsole suites. Risk-based consoles (jobs, integrations, learnings, opportunities, research, strategy canvas, app shell, api client) now have meaningful interaction coverage incl. loading/empty/error states. Remaining untested: AdminConsole internals, drawers/modals, Agent Activity — lower-risk CRUD surfaces; tracked as residual, not blocking. |
| S3-5 | Approval workflow not browser-tested | 1 | **Closed** | `e2e/approvals.spec.ts` drives the real stack: sandbox provider + credential + two `pending_approval` actions via API → UI approve → `approved` → UI execute → `succeeded` → audit events (≥3) + sandbox call log verified → UI reject with reason → `rejected` → API rejects re-execute (403/409) → re-approve conflict. Unauthenticated approve → 401. Found & fixed a real test-isolation defect (unscoped `.first()` clicked the wrong action's Approve). Passes Chromium + WebKit. |
| S3-6 | Worker/job execution not in browser E2E | 4 | **N/A — by design** | Worker is a separate process; job lifecycle is covered by backend E2E (`test_e2e_workers.py`, `test_e2e_f3.py`, `test_stage4_*`). Browser E2E verifies job *status display* via projects.spec cross-project isolation. |
| S3-7 | npm audit: 15 dev-dependency vulnerabilities | 1 | **Closed** | `vitest` 2.1.9→5.x (tinypool RCE chain) and `@typescript-eslint/*` 7→8 + `eslint` 8→9 with flat-config migration (`eslint.config.js` replaces `.eslintrc.cjs`). `npm audit`: **0 vulnerabilities** (was 15 incl. 3 critical). One lint error surfaced and fixed (`no-unused-expressions` in StrategyCanvas). |
| S3-8 | No request-cancellation/timeout UI tests | 1 | **Closed** | `apiFetch` wraps every call with `AbortSignal.timeout(30_000)` (callers may override via `init.signal`); unit test asserts the signal is attached; resilience.spec covers slow/unreachable backend rendering. |
| S3-9 | E2E DB accumulates synthetic rows | 4 | **N/A — by design** | `universal_growth_e2e` is a dedicated disposable database; accumulation is expected and harmless. |

## Stage 4 gaps

| # | Original gap | Class | Status | Remediation / evidence |
|---|---|---|---|---|
| S4-1 | Single uvicorn worker; ~80–125 RPS ceiling; p99 ~1.5s at 25 users | 3 | **Confirmed, deferred to Stage 5** | Re-measured: sustained 10 users × 60s = 86.6 RPS, 0 errors, p50 78ms / p99 500ms. Ceiling is a deployment-architecture property (single process, sync endpoints via threadpool), not a defect. Horizontal scaling decision belongs to Stage 5. |
| S4-2 | `VITE_API_KEY` embeds API key in browser bundle | 1 | **Closed for current deployment model** | Deployment model is explicitly **single-operator/self-hosted** (README "Authorization & Security Boundaries"). The key is a shared operator credential, not a per-user secret; the dashboard is not a public multi-user surface. Documented restriction added to README: do not expose the dashboard publicly or to untrusted users under this model; a session/proxy auth architecture is required before any public deployment (Stage 5 decision). Backend auth unchanged and still mandatory. |
| S4-3 | Worker engine sync SQLAlchemy in asyncio loop | 3 | **Deferred** | No measured failure at tested concurrency; refactor is a design change. Revisit if worker concurrency grows (Stage 5/6). |
| S4-4 | No kill/cancel for `running` jobs | 3 | **Deferred** | Requires cooperative cancellation in handlers; pending/cancelled/queued transitions are all tested. Stage 5/6 scope. |
| S4-5 | Load testing bounded at 25 users / local hardware | 3 | **Closed as far as environment allows** | Added sustained run: 10 users × 60s, 5,197 requests, 0 errors, p99 500ms (`docs/audit/stage4_sustained_load.json`). Ramp results preserved (`stage4_load_results_ramp.json`). No production-scale claims made. |
| S4-6 | Redis FLUSHDB/eviction and PG failover mid-transaction not injected | 2 | **Improved** | Added `test_f5_combined_outage_then_restore_completes`: PG+Redis simultaneously down → worker loop survives, job not falsely completed → dependencies restored → job executes exactly once, single `completed` event. Container-level FLUSHDB/failover injection remains environment-limited (documented). |
| S4-7 | No production job handlers to benchmark | 4 | **N/A** | Phase 8 ships queue/worker infrastructure only; no real job types exist to benchmark. Stage 6. |
| S4-8 | Stage 3 gaps open (see S3-1..S3-9) | — | **See above** | All addressed or classified above. |

## New defects found & fixed during remediation

| # | Defect | Fix |
|---|---|---|
| R1 | `label-content-name-mismatch` on nav buttons (count badge text outside accessible name) | Count badge moved outside `<button>` into `.nav-item` wrapper; removed meaningless hardcoded "0" badge |
| R2 | Project cards: `role="button"` wrapping focusable Edit/Delete buttons (nested-interactive) | Card keeps mouse onClick; real `<button class="project-card-open">` added for keyboard/SR |
| R3 | Status filter pills missing `role="tab"`/`aria-selected` inside `role="tablist"` | Added both attributes |
| R4 | Mobile nav overflow (10 icon buttons > 375px) | `.primary-nav` horizontal scroll ≤620px; icon-rail overrides for `.nav-item` |
| R5 | Integrations console header/table overflow at 375px | `flex-wrap` header, `overflow-x-auto` table, `max-w-52` picker |
| R6 | Muted text below WCAG AA contrast (8 tokens) | Raised to `#8f96a3`/`#9aa0ab` (≥4.5:1 verified computationally) |
| R7 | White text on `bg-sky-600` (4.09:1) | `bg-sky-700` base + `hover:bg-sky-800` (≥5.9:1) |
| R8 | 12 unlabeled `<select>` elements across consoles | `aria-label` added to all |
| R9 | Test mocks missing `total` field → typecheck failures | Fixed in 3 test files |
| R10 | Dead-engine test URLs used `psycopg://` (driver import fails under Application Control policy) | Test-only URLs switched to `psycopg2://` |

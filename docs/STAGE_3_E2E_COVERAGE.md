# Stage 3 — E2E Coverage

All Playwright tests run against the **real** stack: Chromium → Vite dev
server → FastAPI → `universal_growth_e2e` PostgreSQL → Redis DB 1.
Backend runs with `UGA_API_KEY` enforced, so auth is exercised for real.

## Tested workflows (8 tests, all passing)

| Spec | Workflow | Verified |
|---|---|---|
| smoke | Dashboard boot, health pill "All systems operational", all 11 nav items | Browser-visible state + `/health` + `/system/info` |
| smoke | `GET /projects` without key → **401** | Stage-1 auth enforced in E2E env |
| smoke | `GET /projects` with `X-API-Key` → 200 + `{items}` | Auth + API contract |
| projects | Create project via UI modal → appears in list → **persists in PostgreSQL** → survives reload | UI→API→DB round-trip |
| projects | All 7 project-scoped consoles (Jobs, Research, Opportunities, Strategy, Experiments, Learnings, Integrations) load for selected project | No crashes/error boundaries; jobs API returns 200 |
| projects | Cross-project isolation: job created in project A absent from project B's list | Authorization boundary |
| resilience | All `/api/v1/**` aborted → "API unavailable" offline pill | Error handling, no silent failure |
| resilience | 800 ms delayed health → still reaches operational state | Slow-network tolerance |

## Database & Redis verification

- E2E backend connects to `universal_growth_e2e` (asserted at setup;
  alembic head `b2d4f6a8c1e3`).
- Redis URL rewritten `/0`→`/1`; queue key `uga:job-queue` isolated.
- Created projects/jobs verified via authenticated API reads — real
  PostgreSQL rows, not mocks.

## Authorization scenarios

- Unauthenticated → 401 (API-level, real server).
- Authenticated dashboard (VITE_API_KEY → X-API-Key header) → full UI works.
- Cross-project job visibility → isolated (API-level assertion).

## Known limitations

- Chromium only; Firefox/WebKit not installed (documented gap).
- No worker process in E2E — jobs remain `pending`; execution path is
  covered by backend E2E (`test_e2e_workers`), not browser tests.
- Approval workflows (integration actions) tested at API/service level;
  browser coverage limited to console rendering.
- Accessibility: nav uses semantic `<button>`/`aria-label`/`aria-current`
  (verified in markup); no automated axe scan yet (gap register).
- Responsive: sidebar layout uses fixed grid; mobile nav not verified.

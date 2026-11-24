# Stage 3 — Gap Register

| # | Gap | Severity | Impact | Why not fixed | Owner/stage |
|---|---|---|---|---|---|
| 1 | Firefox/WebKit E2E not run | Low | Browser-compat unverified beyond Chromium | Only chromium installed; engines share engine code paths | Stage 4 |
| 2 | No automated accessibility scan (axe) | Medium | A11y regressions could ship silently | Semantics verified manually; axe-core not added | Stage 4 |
| 3 | Mobile/responsive layout untested | Medium | Sidebar may break on small screens | No viewport tests written; layout is desktop-first | Stage 4 |
| 4 | Frontend unit coverage 16% stmts | Medium | Most consoles lack component tests | 11 tests cover critical paths (auth, jobs, integrations, app shell); remaining consoles are CRUD-heavy with shared patterns | Stage 4/6 |
| 5 | Integration approval workflow not browser-tested end-to-end | Medium | Approve→execute path verified at API level only | Requires sandbox adapter + multi-step UI; API tests cover invariants | Stage 6 |
| 6 | Worker/job execution not in browser E2E | Low | Job status transitions verified in backend E2E | Worker is a separate process; out of browser scope | Stage 5 |
| 7 | npm audit: 15 dev-dependency vulnerabilities | Low | Test tooling only; production bundle unaffected | Fix requires major-version bumps in vitest/playwright chain | Stage 4 |
| 8 | No request-cancellation/timeout UI tests | Low | fetch has no AbortController; long requests can hang UI | Would require api.ts changes (feature, not test) | Stage 4 |
| 9 | E2E DB accumulates synthetic rows | Info | `universal_growth_e2e` grows over runs | Dedicated disposable DB by design; truncate manually if needed | — |

## Post-remediation status (see STAGE_3_4_REMEDIATION_REGISTER.md)

| # | Final status |
|---|---|
| 1 | WebKit closed; Firefox environment-blocked (`spawn UNKNOWN`, OS policy) — documented |
| 2 | **Closed** — axe-core scans all 10 consoles, 0 serious/critical violations |
| 3 | **Closed** — 375/768/1440px verified; 2 real layout defects fixed |
| 4 | Improved — 25.2% stmts; risk-based consoles covered; residual documented |
| 5 | **Closed** — browser approval E2E approve→execute→audit→reject passes |
| 6 | N/A — worker lifecycle covered by backend E2E by design |
| 7 | **Closed** — `npm audit` 0 vulnerabilities (vitest 5, eslint 9 flat config) |
| 8 | **Closed** — `apiFetch` applies `AbortSignal.timeout(30s)` to all requests + unit test |
| 9 | N/A — disposable DB by design |

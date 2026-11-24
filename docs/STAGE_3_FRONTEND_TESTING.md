# Stage 3 — Frontend & Browser Testing

## Test architecture

```
apps/dashboard/
├── vitest.config.ts          # Vitest + jsdom + v8 coverage
├── playwright.config.ts      # Chromium E2E, two webServers
├── src/test/setup.ts         # jest-dom matchers
├── src/**/*.test.{ts,tsx}    # unit/component tests (13 tests)
└── e2e/*.spec.ts             # browser E2E (8 tests)
```

- **Unit/component:** Vitest 2 + React Testing Library + user-event.
  API layer mocked via `vi.mock("../lib/api")` (component tests) or
  `vi.stubGlobal("fetch")` (api client tests). No MSW — module/fetch
  mocking is sufficient and avoids extra dependencies.
- **Browser E2E:** Playwright (Chromium only). `webServer` starts:
  1. Backend: `uvicorn app.main:app` on `127.0.0.1:8010` with
     `UGA_ENVIRONMENT=development`, `UGA_DATABASE_URL` →
     `universal_growth_e2e`, `UGA_REDIS_URL` → Redis DB `/1`,
     `UGA_API_KEY=e2e-dummy-key`, `UGA_CORS_ORIGINS=["http://localhost:5174"]`.
  2. Dashboard: `npm run dev -- --port 5174` with
     `VITE_API_BASE_URL=http://localhost:8010`, `VITE_API_KEY=e2e-dummy-key`.

## Environment isolation

- **Database:** dedicated `universal_growth_e2e` (created + migrated to
  head `b2d4f6a8c1e3`). The developer DB `universal_growth` and pytest DB
  `universal_growth_test` are never touched. Creation used the same
  credentials as `UGA_DATABASE_URL`; no secrets in configs.
- **Redis:** logical DB `/1` (same isolation convention as backend E2E).
- **Credentials:** `e2e-dummy-key` is a throwaway literal, not a secret.
- Recreate if dropped: `CREATE DATABASE universal_growth_e2e` then
  `UGA_DATABASE_URL=<e2e-url> alembic upgrade head` from `apps/backend`.

## Commands

```bash
cd apps/dashboard
npm run typecheck          # tsc --noEmit
npm run lint               # eslint
npm run build              # tsc -b && vite build
npm test                   # vitest run (13 tests)
npm run test:coverage      # vitest --coverage (v8)
npx playwright install chromium   # once
npm run test:e2e           # playwright test (8 tests, self-contained servers)
```

## Production-code change made for Stage 3

`src/lib/api.ts`: added optional `VITE_API_KEY` support — every fetch now
merges `authHeaders()` (`X-API-Key` when configured). **Defect fixed:**
the dashboard previously had no way to authenticate; against any backend
with `UGA_API_KEY` set (mandatory outside development), every API call
would 401. This was a Stage-1/security gap, not a test convenience.

## Notes

- Frontend coverage is reported separately from backend coverage
  (v8: statements/branches/functions/lines — see completion report).
- E2E artifacts (`e2e-report/`, `e2e-artifacts/`, `coverage/`) are
  git-ignored via `apps/dashboard/.gitignore`.
- `npm audit` reports 15 vulnerabilities in dev dependencies
  (vitest/playwright chain) — recorded in the gap register; none affect
  the production bundle (`vite build` output unchanged in deps).

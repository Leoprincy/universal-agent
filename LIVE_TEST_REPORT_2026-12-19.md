# UGA Live Test Report — 2026-12-19

Scope: (1) merge `feature/agent-workspace` → `main`, (2) live SearXNG research +
prospect discovery for Frenvi, (3) supervised email loop — **not run, awaiting
credentials**.

Environment: macOS, Homebrew Postgres 17 + Redis (dev/tests), Colima Docker
(runtime), SearXNG run from source at 127.0.0.1:8888 (dev) and as a compose
service (prod stack). Model provider: `mock` everywhere — no Ollama/API key
exists on this machine. All figures below are real command/API output.

---

## PART 1 — Merge: **PASS**

- PR #1 (`feature/agent-workspace` → `main`) merged as `e8b7185`.
- Merge conflicts with `main`'s docs consolidation resolved; Stage 22/23 docs
  preserved as appendices in `information.md`; `UGA_INTEGRATION_RELIABILITY_AUDIT.md`
  SearXNG addendum preserved.
- Backend pytest: **1196 passed, 0 failed** (real PostgreSQL + Redis; DBs at head
  `n8o9p0q1r2s3`). Note: `psycopg2-binary` had to be installed in the venv —
  several failure-path tests use `postgresql+psycopg2://` URLs.
- Dashboard: `tsc --noEmit` clean, `eslint` clean, vitest **34/34**, `vite build` OK.
- Production stack (`docker-compose.prod.yml`, project `uga-prod`, env
  `.env.production`): all images built; postgres/redis/searxng/api/worker/
  dashboard/migrate all up.
  - `GET /api/v1/health` → **200** (db+redis+queue connected)
  - `GET /api/v1/projects` no key → **401**; bad key → **401**; valid key → **200**
  - Dashboard → **200**
  - Prod DB `alembic_version` = **`n8o9p0q1r2s3`** (head, single head confirmed)
  - In-stack SearXNG JSON query from api container → 20 results
- Screenshots: 204 files untracked via commit `c7a2e77`, gitignore rules added,
  files remain local-only.
- Kill switch: **not set** — no project has `execution_disabled`; dev DB had 0
  projects at check time. Left as found.

## PART 2 — Live research via SearXNG: **PARTIAL**

Frenvi project created (slug `frenvi`, id `c554db52-…`). Two live runs:

### Intelligence/research run `dc17a8ad` (provider=searxng)
- 4 queries generated, **16 results, 4 pages fetched, 8 evidence records, 3
  findings, 0 opportunities created** (2 duplicates suppressed).
- Model: `mock-deterministic-v1`, 2 model calls, ~13 s.
- All 4 page fetches **failed** and were recorded honestly:
  - 2× `too_many_redirects` (ScienceDirect bot walls)
  - 2× `response_too_large` (Internshala, Dataintelo exceed size cap)
- Query quality defect: only 1 of 4 queries came from the objective; the others
  were derived from project fields ("mobile app", "all people searching",
  "mobile_app market trends") and returned **11 irrelevant results** out of 16
  (Wikipedia "Mobile app", AWS, people-search spam, Google Trends…).

### Control run `817513de` (no search provider configured)
- 0 queries / 0 results — provider gating works; nothing faked.

### Discovery run `d4fc93b8` (provider=searxng, profile "Indian hourly job
### seekers 18+")
- 8 queries planned, **6 executed** (all 0 errors, 0.5–2.4 s each), **60 results,
  10 pages fetched, 50 candidates, 3 prospects persisted, 6 evidence records.**
- Comparison run `795fc2f2` on `hn_algolia` (before env fix): 50 results →
  **0 prospects**.

### Manual verification (real source pages fetched by hand)
- Findings: NITI Aayog gig-economy PDF → 200 ✓ relevant; Internshala
  part-time-jobs article → 200 ✓ relevant; 2 ScienceDirect papers + Dataintelo
  report → 403 to bots (real pages, content unverifiable); remaining 11 findings
  irrelevant (bad queries above). **~5/16 results relevant.**
- Prospects: all 3 source URLs resolve, but **0/3 are actual prospects** — they
  are a UNESCO glossary entry and two job-board listing pages misclassified as
  `customer_prospect`. Evidence stored is honest search snippets/page text.

### Smallest fixes (not applied — would be code changes)
1. Feed the objective text into discovery query generation (it currently only
   uses target-profile keywords).
2. Raise/stream the fetch size cap or use a readability extractor for large
   pages; ScienceDirect needs a different fetch strategy or should be skipped.
3. Prospect classifier: reject job-board/glossary/aggregator domains and
   require organization-like evidence before persisting.

## PART 3 — Live email loop: **NOT RUN — awaiting inputs**

Needed in `.env.production` (file already created, gitignored):
- `UGA_SMTP_HOST`, `UGA_SMTP_PORT`, `UGA_SMTP_USERNAME`, `UGA_SMTP_PASSWORD`
  (+ `UGA_SMTP_TLS`, `UGA_SMTP_FROM` if applicable)
- `UGA_IMAP_HOST`, `UGA_IMAP_PORT`, `UGA_IMAP_USERNAME`, `UGA_IMAP_PASSWORD`
  (+ `UGA_IMAP_FOLDER`, `UGA_IMAP_TLS` if applicable)
- `UGA_OUTREACH_TEST_ALLOWLIST` = the 2–3 test addresses (hard allow-list)
- Reply mode stays `draft_only`; kill switch stays unset.

Fallback if no mailbox creds: the `mailtest` compose profile (GreenMail,
SMTP :3025 / IMAP :3143) is already in `docker-compose.prod.yml` and Colima is
running — one command brings it up.

## Open risks / honest gaps
- Model provider is `mock` — all "AI" steps are deterministic stubs. Real
  research quality needs Ollama or an OpenAI-compatible key.
- SearXNG from source works, but engine-level CAPTCHA/403 rates on this IP are
  unknown at scale; the in-stack instance is verified for JSON only.
- Discovery prospect yield is currently ~0 valid prospects per run; do not point
  it at real outreach until the classifier fix lands.
- Prod stack is still running (`uga-prod-*`); local dev API+worker on :8000 and
  SearXNG on :8888 also still up.

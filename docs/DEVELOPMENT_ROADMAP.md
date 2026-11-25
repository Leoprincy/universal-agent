# Development Roadmap

This roadmap formalizes the sequential eight-phase development model for Universal Autonomous Growth Agent (UGA), preserving the original domain boundaries, scope definitions, and phase exit principles.

## Completed and Active Phases

### Phase 1 — Project Foundation
- Establish the repository, backend, dashboard, local infrastructure, configuration, health reporting, documentation, and baseline checks.
- Keep PostgreSQL and Redis connectivity optional so the API can start before infrastructure is available.
- Establish core configuration and system info APIs.

### Phase 2 — Domain Model and Persistence
- Define products/projects, ownership, lifecycle rules, and SQLAlchemy domain models.
- Introduce reviewed Alembic database migrations.
- Support project persistence and database-level unique constraints.

### Phase 3 — Product Workspace
- Add CRUD APIs and dashboard flows for projects with authorization boundaries appropriate to the deployment model.
- Support slug generation, collision handling, pagination, and status filtering.
- Implement server-derived single-tenant identity and API key security guards.

### Phase 4 — Research Records and Growth Opportunities
- Define research source provenance (`observed_at`, `published_at`, `collected_at`, `created_at`), evidence preservation, and source-type-specific validation.
- Implement growth opportunities with four-part taxonomy (`problem_statement`, `hypothesis`, `proposed_mechanism`, `target_audience`).
- Enforce deterministic priority matrix (`p0_urgent`, `p1_high`, `p2_medium`, `p3_low`) and bounded confidence score (`0.00` to `1.00`).
- Implement opportunity review lifecycle state machine (`draft`, `in_review`, `approved`, `rejected`, `archived`) with mandatory explanatory reasons.
- Establish immutable append-only status history ledger with composite project-integrity foreign keys.
- Implement many-to-many opportunity/research associations with contextual linking notes.
- Provide comprehensive dashboard interfaces: Research Vault, Opportunities Board, Detail Drawer, Evidence Linker, and Transition Modal.

### Phase 5 — Strategy & Goals (Completed)
- Introduce growth strategies with declarative budget envelopes, ISO-4217 currency validation, strategic vision, constraints, and time horizons.
- Implement measurable strategic goals and key results with baseline, current, and target metrics.
- Support direction-aware progress calculations for both increasing metrics and decreasing metrics (lower is better) with zero-division safeguards.
- Establish strategy lifecycle state machine (`draft`, `in_review`, `approved`, `active`, `completed`, `archived`) with mandatory explanation reasons for consequential transitions.
- Enforce opportunity status revalidation upon strategy review and approval (all linked opportunities must be approved).
- Maintain immutable append-only ledgers for strategy status history and goal metric progress updates with server-derived actor identity.
- Enforce project-level composite foreign keys across strategies, goals, history, updates, and opportunity associations.
- Provide comprehensive REST API endpoints and full test suite covering CRUD, transitions, associations, and multi-tenancy isolation.
- Provide dashboard interfaces: Strategy Canvas, Detail Drawer, Goal Editor, Goal Progress Tracker, Opportunity Linker, and Strategy Transition Modal.
- Database migration `e5b2c3d4e6f7` verified and applied to application database.

## Future Phases (Not Started)

### Phase 6 — Execution Adapters (Completed)
- Add opt-in provider integrations behind interfaces, with credential management, rate limits, audit trails, and safety controls.
- Maintain strict sandbox isolation for any third-party marketing, messaging, or ad channel.
- Implemented: provider registry with replaceable adapter protocol, write-only Fernet-encrypted credential storage (fails closed without `UGA_CREDENTIAL_ENCRYPTION_KEY`), approval-gated action lifecycle bound to immutable payload hashes with configurable TTL expiry, DB-locked shared rate limiting, single-execution guarantees, sandbox-only enforcement, and append-only event/call audit ledgers.
- Ships the built-in `sandbox` adapter only; real provider adapters are added behind the same interface when a concrete use case exists.

### Phase 7 — Measurement and Learning (Completed)
- Model events and outcomes, attribution limitations, and repeatable evaluation before any automated optimization.
- Distinguish correlation from causation; ground learning in observable metrics.
- Implemented: project-scoped experiments under strategies (optional goal link), append-only outcomes with supersession-based corrections, deterministic success-criteria evaluation (`succeeded`/`failed`/`inconclusive` — insufficient data is never success), append-only evaluation history, and candidate→validated/rejected learning records with verified evidence references. Validated learnings are exposed via `GET /learnings/validated` as the integration point for future recommendation workflows (no recommendation engine exists yet). Experiment lifecycle transitions are row-locked and fully audited; project deletion is blocked by all Phase 7 audit tables. Dashboard: Experiments and Learnings consoles.

### Phase 8 — Background Tasks and Queue
- Choose a Redis-backed task library only after job lifecycle, retries, observability, and idempotency are specified.
- Support background task execution and job monitoring.

## Phase Exit Principles

- Each phase introduces a small domain boundary and tests its API contract.
- External services remain optional and configurable; self-hosted operation remains supported.
- Destructive or externally visible campaign actions require explicit product-level safeguards.
- Provider and model choices are made against a concrete use case rather than embedded in foundational modules.

## Gap-Closure Stages (Post-Phase-8 Audit)

Independent audit verdict: CONDITIONAL PASS. Remediation proceeds in stages; each requires its own verification before the next begins.

- **Stage 1 — Security hardening (done):** mandatory `UGA_API_KEY` outside `development`; constant-time comparison; docs endpoints disabled outside development; credential-encryption and approval-boundary verification. Commits `c9d2881`, `616d427`, `f4a1fab`.
- **Stage 2 — Test coverage (done):** pytest-cov branch coverage (87%→91%), 29 risk-based tests, one defect fixed (naive/aware datetime in `GoalService.record_progress`). Commit `f9faa5b`.
- **Stage 3 — Frontend & browser testing (PASS):** Vitest+RTL component tests (31), Playwright E2E on Chromium + WebKit against real backend/PostgreSQL/Redis (48), axe-core a11y scans on all 10 consoles (0 serious/critical), responsive 375/768/1440px, browser approval-workflow E2E, `VITE_API_KEY` auth support, npm audit clean. Firefox blocked by OS policy (documented). See `docs/STAGE_3_*.md` and `STAGE_3_4_REMEDIATION_REGISTER.md`.
- **Stage 4 — Performance & reliability (PASS):** bounded httpx load harness — ramp 1→25 users (0 errors post pool fix) + 60s sustained run (86.6 RPS, 0 errors, p99 500ms); stuck-`queued`-job redispatch fix; bounded Redis health check; configurable DB pool; combined PG+Redis outage+restore test; 20 new reliability/concurrency tests (real-PG claim races). See `docs/STAGE_4_*.md` and `STAGE_3_4_REMEDIATION_REGISTER.md`.
- **Stage 5 — Operational independence (done):** liveness/readiness split (`/health/live` + bounded `/health`); scheduler single-owner via PG advisory xact lock; scheduler + stale-queued visibility in `/ops/overview`; cooperative running-job cancellation (`cancel_requested` flag → worker cancels handler); request-ID logging; backup script + verified isolated restore; clean-DB migration verified; deployment/recovery/runbook docs. See `docs/STAGE_5_*.md`.**
- **Stage 6 — Autonomous intelligence (implemented, first slice):** modular `app/intelligence` package — replaceable model providers (mock/ollama/openai_compatible), pydantic output contracts, autonomy levels 0–2 with double enforcement, bounded orchestrator (model-call budget, source caps, JSON-repair retry, cooperative cancel), provenance-tagged `knowledge_items`, real `GrowthOpportunity`/`GrowthStrategy` outputs, REST API + Intelligence dashboard page. Gap closure + remediation: SSRF-hardened fetcher (pinned-IP connect), connector architecture (`hn_algolia` live-verified; DDG Lite bot-blocked, documented), usage accounting, knowledge freshness/supersession, hard run deadlines + `timed_out`, prompt-injection hardening, live `ollama` and `openai_compatible` verification, Playwright e2e green on Chromium/WebKit/Firefox. Levels 3–4 reserved; no external execution. See `docs/STAGE_6_*.md`.

# Master Architecture

## Purpose and boundaries

Universal Autonomous Growth Agent is intended to become a self-hosted platform that can support multiple products and, over time, research markets, identify growth opportunities, plan campaigns, acquire customers, measure outcomes, and learn from results. This repository implements only the local project foundation: an HTTP API, a status dashboard, and PostgreSQL/Redis development infrastructure.

No AI model, browser automation, campaign orchestration, product records, or job worker is installed or simulated. Phase 6 adds an `app/integrations` adapter layer: provider registry, encrypted credential codec, approval-gated action service, shared rate limiting, and append-only audit ledgers. Only the built-in `sandbox` adapter ships; real providers plug in behind the `IntegrationAdapter` protocol without touching orchestration. Phase 7 adds the measurement domain: `Experiment` (bounded hypothesis test under a strategy, optional goal link), append-only `ExperimentOutcome` (supersession-based corrections), append-only `ExperimentEvaluation` (deterministic success-criteria verdicts: succeeded/failed/inconclusive — insufficient evidence is never success), `ExperimentStatusHistory` (row-locked, monotonically sequenced audit), and `LearningRecord` (candidate→validated/rejected with verified evidence references). `GET /learnings/validated` is the service-level integration point for future recommendation workflows; no recommendation engine exists yet.

## Current shape

```text
React + TypeScript dashboard (Vite)
            │ HTTP / JSON, /api/v1
            ▼
FastAPI application
  ├── API routes → application services
  ├── Pydantic response contracts
  ├── centralized settings and logging
  └── infrastructure adapters
       ├── SQLAlchemy → PostgreSQL
       └── Redis client → Redis
```

The dashboard owns presentation and calls the API over a versioned JSON boundary. Route handlers are thin: health aggregation lives in `app/services/health.py`; connection details live behind database adapters. The backend defines asynchronous connectivity-check contracts so later implementations can replace a library or service without changing the API shape.

## Backend organization

- `app/api`: route registration, dependencies, and HTTP endpoints.
- `app/core`: environment configuration, logging, infrastructure protocols, and application errors.
- `app/database`: SQLAlchemy and Redis lifecycle adapters; migration support is initialized without a premature domain schema.
- `app/schemas`: validated public response models.
- `app/services`: application-level orchestration.
- `tests`: API, configuration, lifecycle, and opt-in infrastructure checks.

Configuration is centralized in `Settings`, loaded from `UGA_`-prefixed environment variables and the repository-root `.env` when present. Secret URLs are represented as `SecretStr` and are not returned by system information endpoints. The application creates and closes infrastructure clients inside FastAPI's lifespan. A health check performs live connectivity probes when a URL is configured; it never reports an unconfigured service as connected.

## Frontend organization

The dashboard is a single React application with typed API response contracts, a small HTTP client, and separate page views for Overview, Projects, Agent Activity, and Settings. Overview and Settings use backend health and system-info responses. Projects and Activity currently present explicit empty states because no domain data or mutation APIs exist yet.

The frontend can be replaced independently as long as it continues to use the versioned API contract. Shared response examples are documented in `shared/contracts/api-v1.md`.

## Data and infrastructure

PostgreSQL is the durable relational store and SQLAlchemy is the backend access layer. Alembic is included for future schema migrations; no domain tables or initial migrations are defined in this foundation. Redis is provisioned for future ephemeral coordination and background jobs, but no queue or worker is started. Docker Compose runs only these two local services, stores data in named volumes, binds published ports to loopback, and checks service readiness.

## Decisions that keep upgrades local

1. **Versioned HTTP boundary.** Routes live under `/api/v1`; future response changes can be managed without binding the browser directly to Python internals.
2. **Pydantic contracts.** External payloads are validated models, making schema changes explicit and allowing TypeScript clients or generated schemas to be introduced later.
3. **Infrastructure behind adapters.** Database and Redis connectivity are small replaceable components. A different SQL driver, cache, queue, or hosted endpoint can be introduced behind the same application-facing contracts.
4. **No provider-specific AI coupling.** The initial repository has no AI SDK or model. A future provider interface can be selected when a concrete use case and deployment constraints are known.
5. **Configuration outside source.** URLs, ports, CORS, and runtime mode come from environment configuration; the checked-in example is only a local template.
6. **Single deployable application.** The API and dashboard remain a modular monolith for now. Domain boundaries can be extracted later only when operational needs justify it.
7. **Redis is optional to the app process.** A missing Redis URL degrades health reporting without preventing the API from starting, keeping local development and future deployment choices flexible.

## Stage 6 — intelligence layer

`app/intelligence` adds a bounded, auditable growth-intelligence workflow on top of the
existing platform. An `intelligence.run` job (ordinary queue/worker/cancel machinery)
executes level-gated steps — context → research → synthesis → opportunities → strategy —
recording each step in `intelligence_run_steps`. Model access goes through a replaceable
provider abstraction (`mock` | `ollama` | `openai_compatible`); all output is validated
against pydantic contracts and stored as provenance-tagged `knowledge_items`
(`mock_simulated`/`model_hypothesis`, never `verified`). Opportunities and strategies are
created through the existing domain services, so lifecycle, history, and approval
boundaries are unchanged. Autonomy is capped at level 2 (plan); levels 3–4 and all
always-approval actions (spend, publish, contact, delete, security) have no execution
path. API: `/projects/{id}/intelligence*`; dashboard: Intelligence console.
Gap closure added: SSRF-hardened research fetcher (single-resolution pinned-IP
connect, redirect revalidation), connector architecture (`hn_algolia` live-verified
against the official HN Algolia API; `duckduckgo_lite` implemented, bot-challenge
blocked and documented), per-call usage accounting (`intelligence_usage_records`
+ `/usage`), knowledge freshness (TTL/`stale`/supersession), hard run deadlines
(`deadline_at` + monotonic enforcement → `timed_out`), prompt-injection
delimiters with adversarial tests, and live-verified `ollama` +
`openai_compatible` (Ollama `/v1`) provider paths. Playwright e2e passes on
Chromium, WebKit, and Firefox. Details: `docs/STAGE_6_*.md`.

## Operational behavior

`GET /api/v1/health` returns HTTP 200 with `healthy` only when both configured infrastructure dependencies respond. Missing or unreachable dependencies produce `degraded`, with a per-component state of `not_configured` or `unavailable`. `GET /api/v1/system/info` returns only application name, version, and environment. Error responses use a common envelope, and unexpected server errors are logged without exposing exception contents to clients.

## Stage 5 — operational layer

The job worker (`python -m app.workers`) is a single asyncio process multiplexing N claim loops plus a maintenance loop (outbox publish → scheduler tick → heartbeat). PostgreSQL is the sole authoritative store; Redis carries rebuildable queue IDs and heartbeat hashes. The scheduler is single-owner across worker processes via `pg_try_advisory_xact_lock`. Health is split into liveness (`/health/live`, dependency-free) and readiness (`/health`, bounded 2.5s per dependency). `/ops/overview` exposes worker/scheduler heartbeats, queue depth, job/outbox counts, expired leases, and stale-queued indicators. Running jobs support cooperative cancellation through a persisted `cancel_requested` flag the worker polls and honours before marking completion. Request correlation uses `X-Request-ID` propagated into structured log records. Backup/restore, migrations, deployment, and recovery are documented in `docs/STAGE_5_*.md`.

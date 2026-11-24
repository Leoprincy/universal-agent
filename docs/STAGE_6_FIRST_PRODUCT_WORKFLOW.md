# Stage 6 — First-Product Workflow

## Repository verification (honest finding)

The Stage 6 brief identified **Frenvi, an Android part-time-jobs application**, as the
first target product "per repository documentation". Verification result: **no reference
to Frenvi exists anywhere in this repository** (searched all docs, README, code, history
references). The product-agnostic architecture is therefore the correct deliverable; the
demo below uses Frenvi only as an *illustrative* project the operator can create.

## Product registration

UGA is product-agnostic: any `Project` is a product/business context. Register via
`POST /api/v1/projects` (name, description, target_audience, category; website/app-store
URLs in `metadata_json`).

## The implemented vertical slice

1. **Register/select product** — Projects console / `POST /projects`.
2. **Supply context** — project fields + optional `source_urls` (e.g. the app's store
   listing or landing page).
3. **Start a bounded run** — `POST /projects/{id}/intelligence` with objective +
   autonomy level (0–2) → creates `IntelligenceRun` + `intelligence.run` job.
4. **Worker executes** — `intelligence.run` handler → orchestrator: context → research →
   synthesis → opportunities → strategy (per level).
5. **Sourced findings** — `knowledge_items` with provenance + confidence, visible in the
   run detail API and dashboard.
6. **Ranked opportunities** — real `GrowthOpportunity` rows (draft, scored priority,
   validation method, evidence refs) visible in Opportunities board.
7. **Structured strategy** — real `GrowthStrategy` row with KPIs, milestones, success/
   failure criteria, proposed actions — visible in Strategy canvas.
8. **Dashboard** — Intelligence page: create run, watch steps, inspect provenance,
   cancel.
9. **Approval gate** — strategies/opportunities remain drafts; `proposed_actions` carry
   `requires_approval`; nothing executes externally. Level 3+ rejected.
10. **Decision & learning** — run detail preserves the full audit trail; opportunities/
    strategies enter the existing review/approval/experiment pipelines for human decision.

## Demonstrated with mock provider (deterministic)

A level-2 run on a "part-time jobs app" project yields: 3 mock-labelled findings
(customer friction, geographic demand, competitor gap), 2 mock-labelled opportunities
(same-day shift alerts, employer posting wizard), 1 mock-labelled strategy draft
("Campus-first hourly growth", 90-day horizon, KPIs, milestones, approval-flagged
proposed actions). Every artifact is stamped `simulated`/`mock_simulated` — this is a
pipeline demonstration, **not** real market research and **not** a growth outcome.

## Frenvi-specific analysis areas (when registered)

The brief's candidate areas — student/job-seeker segments, employer acquisition, job
supply/demand, store discoverability, onboarding friction, activation, retention,
geographic expansion, trust & safety, acquisition channels — map onto run `objective`
text and `source_urls` (Play Store listing, landing page). No Frenvi-specific code exists
or is needed; the workflow is identical for any product.

## What this slice does NOT do for the first product

- No real app-store data, reviews, or market data (no connectors yet).
- No ad campaigns, outreach, or publishing — by design.
- No measured outcomes — experiments/measurement remain the existing (manual) pipeline.

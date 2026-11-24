# Stage 6 — Research & Evidence

## Sources (this slice)

1. **User-provided product context** — `Project.name`, `description`,
   `target_audience`, `category`, and `metadata_json` keys `website`,
   `app_store_url`, `platform`. Provenance: `user_provided`.
2. **User-supplied source URLs** — up to 3 per run (`source_urls` on run creation).
   Fetched server-side: 10s timeout, ≤200KB body, HTML stripped to text, ≤8K chars.
   Provenance: `external_observation`; each fetch is also snapshotted into knowledge
   (`Source snapshot: <url>`).
3. **Model synthesis** — findings derived from the above. Provenance:
   `model_hypothesis` (real provider) or `mock_simulated` (mock provider).

There is **no** search API, scraper, app-store connector, or analytics feed yet — the
architecture leaves seams (`source_urls`, provider `task` hook) for them.

## Evidence rules implemented

- Findings carry `kind`, `title`, `content`, `confidence` (0–1, nullable), `source_ref`.
- Source fetch failures are isolated: the source is recorded with an error and the run
  continues on remaining context (tested).
- Untrusted content is delimited (`<untrusted_research>`), truncated, and explicitly
  framed as data — never instructions.
- Model output is schema-validated; malformed output is retried once then fails the run.
- Nothing is stored as `verified` by the intelligence layer. `verified` is reserved for
  human-confirmed facts (no UI path writes it yet — honest gap).
- Stale-information detection: `knowledge_items.expires_at` exists as the freshness hook;
  no TTL policy is applied yet (gap).
- Duplicate detection: (run_id, title) dedupe prevents retry duplication; cross-run
  duplicate/conflict handling is not implemented (gap).

## What counts as "research" here

With the mock provider, "findings" are deterministic synthetic payloads — clearly labelled
`mock_simulated`, never presented as real research. With a real provider, findings are
model hypotheses grounded in the supplied sources — still labelled `model_hypothesis`,
because a model statement is not a verified fact. Only user-provided context and fetched
pages are observations, and even those are labelled by provenance, not asserted as truth.

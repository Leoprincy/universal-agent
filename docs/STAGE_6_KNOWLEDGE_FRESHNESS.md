# Stage 6 — Knowledge Freshness & Provenance

## Provenance taxonomy (enforced)

| Provenance | Meaning | `last_verified_at` | `expires_at` |
|------------|---------|--------------------|--------------|
| `verified` | Human-confirmed fact | set | never auto-expires |
| `user_provided` | Stated by the user | set | never auto-expires |
| `external_observation` | Fetched/connector data | set | TTL (default 30d) |
| `model_hypothesis` | Model-generated claim | — | TTL |
| `mock_simulated` | Mock-provider output | — | TTL |
| `unverified_assumption` | Explicit assumption | — | TTL |

A model-generated statement can never become `verified` by being stored —
provenance is assigned by the orchestrator, not the model, and there is no code
path that promotes provenance automatically.

## Freshness fields (migration `a1b2c3d4e5f6`)

- `last_verified_at` — collection/verification timestamp where applicable.
- `expires_at` — set for TTL-governed provenances from
  `UGA_KNOWLEDGE_TTL_DAYS` (default 30).
- `stale` — computed at read time (`expires_at < now`); surfaced in API
  responses and the dashboard as an orange **stale** badge. Stale items remain
  queryable (history preserved) but are visually and programmatically distinct.

## Deduplication & conflict handling (`orchestrator._knowledge`)

1. **Per-run dedupe** — same (project, run, title) returns the existing row;
   retries cannot duplicate findings.
2. **Cross-run dedupe** — same (project, kind, title):
   - identical content+provenance → returns prior row, no insert;
   - differing content → new row with `metadata_json.previous_version` = prior id
     and `relationship` = `"supersedes"` (or `"duplicate"`), preserving full
     history rather than overwriting.

## API

- `GET /projects/{id}/intelligence/knowledge` — filters `kind`, `provenance`;
  each item includes `last_verified_at`, `expires_at`, `stale`.
- Knowledge embedded in run detail uses the same serializer.

## Dashboard

`KnowledgeCard` shows provenance badge, stale badge, confidence, source ref,
verified/expiry/collected timestamps.

## Tests

`test_stage6_gap_closure.py`: TTL expiry → stale flag in API; provenance →
timestamp mapping; cross-run supersession metadata; per-run retry dedupe.

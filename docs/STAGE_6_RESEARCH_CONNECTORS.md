# Stage 6 — Research Connectors

## Architecture (`app/intelligence/connectors.py`)

Connector contract:

```python
class ResearchConnector(Protocol):
    name: str
    simulated: bool
    async def search(self, query: str, *, max_results: int,
                     timeout: float | None = None) -> list[SourceResult]
```

`SourceResult` carries `type`, `ref` (canonical identifier/URL), `title`,
`url`, `content` (snippet/extract — data, never instructions), `connector`
name, `simulated` flag, `retrieved_at` timestamp, and a `metadata` dict
(provider-specific fields like points/author). Mock results are always
`simulated=True` and never confused with live research.

`configured_connector(settings)` returns the connector selected by
`UGA_RESEARCH_SEARCH_PROVIDER` (`none` default). Connectors are
project-agnostic but every result is stamped with provenance
(`external_observation`) and stored as project-scoped knowledge.

Design properties:

- **Error isolation** — a connector failure degrades to "no connector results"
  with a warning; the run continues on user context + source URLs.
- **Bounded** — `max_results` capped, per-request timeout passed through to
  the fetcher (and tightened by the run deadline when active), one request
  per run per connector.
- **Provenance** — results become `external_observation` knowledge items with
  `source_ref` = connector name + URL; `retrieved_at`/`last_verified_at`
  recorded.
- **Untrusted** — connector text passes through the same `<untrusted_research>`
  wrapping and `_sanitize_untrusted` escape-stripping as fetched pages.
- **Secured transport** — connectors fetch through `fetch_public_url`
  (SSRF-hardened: scheme/port allowlist, single-resolution pinned-IP connect,
  redirect revalidation, size/time bounds, no credential forwarding).
- **No bypass** — connectors use only documented public endpoints; no
  CAPTCHA/auth circumvention. Bot challenges are respected and documented.

## Implemented connectors

### Hacker News via Algolia (`hn_algolia`) — LIVE-VERIFIED

- Endpoint: `https://hn.algolia.com/api/v1/search` (official public Algolia
  HN API, no API key, documented rate limits).
- Query params: `query`, `hitsPerPage`, `tags=story`.
- Parses JSON hits → `SourceResult` per story: title, URL (falls back to the
  `news.ycombinator.com/item?id=` permalink when the story has no URL),
  `story_text` excerpt, and metadata (`points`, `num_comments`, `author`,
  `created_at_i`, `hn_object_id`).
- Fails closed: fetch error, empty body, or non-JSON → empty list + warning.
  Never fabricates results.
- **Live evidence (2025-11-25)**: real query returned HTTP 200 with real HN
  stories (points/comments/author populated); the same data flowed through a
  full intelligence run — synthesis findings referenced live connector
  content (e.g. "HN Connector & Ollama Integration Potential").
- Deterministic parse test: `test_hn_algolia_connector_parses_real_payload_shape`
  in `test_stage6_gap_closure.py` (canned payload matching the real Algolia
  response shape, including `url: null` permalink fallback).

### DuckDuckGo Lite (`duckduckgo_lite`) — implemented, live BLOCKED

- Endpoint: `https://lite.duckduckgo.com/lite/` (GET, `q` param), parsed via
  the fetcher's opt-in `include_raw` mode.
- **Live verification status — BLOCKED (documented, not bypassed)**: live
  calls return DuckDuckGo's bot-detection challenge page. This is DDG's
  anti-automation policy. The connector correctly parses without crashing,
  filters self-referential/DDG-internal links, and is covered by deterministic
  fixture tests. Retained for environments where DDG serves results.

### Mock (`mock_search`) — deterministic, simulated

- Returns labelled simulated results for tests/dry runs; `simulated=True`
  propagates to provenance (`mock_simulated`).

## Configuration

| Setting | Default | Purpose |
|---------|---------|---------|
| `UGA_RESEARCH_SEARCH_PROVIDER` | `none` | `none` \| `mock_search` \| `duckduckgo_lite` \| `hn_algolia` |
| (future) connector keys | — | per-connector `SecretStr` settings |

## Tests

- `test_stage6_gap_closure.py`: connector parsing (fixtures incl. real
  Algolia payload shape), error isolation (connector raises → run
  continues), provenance stamping, simulated flag.
- `test_stage6_fetcher.py`: raw-HTML mode used by the connector.
- Live verification: `hn_algolia` confirmed against the real endpoint and
  inside a full intelligence run (see `STAGE_6_MODEL_PROVIDER_VERIFICATION.md`).

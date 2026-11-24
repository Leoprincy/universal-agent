# Stage 6 — Research Connectors

## Architecture (`app/intelligence/connectors.py`)

Connector contract:

```python
class ResearchConnector(Protocol):
    name: str
    async def search(self, query: str, *, max_results: int) -> list[ResearchResult]
```

`ResearchResult` carries `title`, `url`, `content` (snippet/extract),
`source` (connector name), `fetched_at`, and `simulated` flag so mock/dry-run
results are never confused with live research.

`configured_connector(settings)` returns the connector selected by
`UGA_RESEARCH_SEARCH_PROVIDER` (`none` default, `ddg_lite` available). Connectors
are project-agnostic but every result is stamped with provenance
(`external_observation`) and stored as project-scoped knowledge.

Design properties:

- **Error isolation** — a connector failure degrades to "no connector results"
  with a warning; the run continues on user context + source URLs.
- **Bounded** — `max_results` capped (≤5), per-request timeout via the fetcher,
  rate-limit friendly (single request per run).
- **Provenance** — results become `external_observation` knowledge items with
  `source_ref` = connector name + URL; `last_verified_at` set at collection.
- **Untrusted** — connector text passes through the same `<untrusted_research>`
  wrapping as fetched pages.
- **No bypass** — connectors use only public endpoints; no CAPTCHA/auth
  circumvention. DDG Lite's bot challenge is respected (documented below).

## Implemented connector: DuckDuckGo Lite (`ddg_lite`)

- Endpoint: `https://lite.duckduckgo.com/lite/` (GET, `q` param).
- Parses the HTML result table via the fetcher's opt-in `include_raw` mode;
  extracts result links + snippets; skips self-referential/DDG-internal links.
- No API key required; no authentication.

### Live verification status — BLOCKED (documented)

A live call on 2025-11-25 returned DuckDuckGo's bot-detection challenge page
("bots use DuckDuckGo too… complete the following challenge") instead of results.
This is DDG's anti-automation policy, not a connector defect. The connector:

- Correctly parsed the challenge page without crashing (returned 0 real results
  after self-link filtering — verified live).
- Is fully covered by deterministic contract tests (`test_stage6_gap_closure.py`)
  using canned HTML fixtures.

To get live results, configure a different `UGA_RESEARCH_SEARCH_PROVIDER` or add
a connector with an authorised API key (e.g. a search API with credentials).
Connector credentials, when added, must use `SecretStr` settings and never appear
in prompts/logs.

## Configuration

| Setting | Default | Purpose |
|---------|---------|---------|
| `UGA_RESEARCH_SEARCH_PROVIDER` | `none` | `none` or `ddg_lite` |
| (future) connector keys | — | per-connector `SecretStr` settings |

## Tests

- `test_stage6_gap_closure.py`: connector parsing (fixtures), error isolation
  (connector raises → run continues), provenance stamping, simulated flag.
- `test_stage6_fetcher.py`: raw-HTML mode used by the connector.

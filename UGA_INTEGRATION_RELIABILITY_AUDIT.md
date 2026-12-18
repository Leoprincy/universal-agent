# UGA Production Integration Reliability Audit

Date: 2026-12-14. Scope: Ollama provider, model timeouts/malformed output, search/research connectors, credentials, retries/fallback, dependency risk. Provider abstraction, Ollama default, env-based model config — all preserved; no config changed.

## Integrations inventory

| Integration | Mechanism | Auth |
|---|---|---|
| Ollama (`ollama`) | OpenAI-compatible `/v1/chat/completions` via `host.docker.internal:11434` (prod) | none (local) |
| `openai_compatible` | same client class, configurable base URL | `SecretStr` bearer |
| `mock` | deterministic offline provider | none |
| Brave Search | `api.search.brave.com` JSON API | `UGA_BRAVE_SEARCH_API_KEY` → `SecretStr`, header-only |
| Hacker News / DuckDuckGo | HTML connectors through SSRF-hardened `fetch_public_url` | none |
| Nominatim (OSM) | keyless public geocoding | none |
| NVD / KEV (security research) | public feeds via fetcher | none |

## Verified sound (code inspection + live tests)

- **Timeouts:** provider `DEFAULT_CALL_TIMEOUT=300s`, per-call `timeout` param tightens (never loosens) via `min()`; orchestrator additionally clamps each call to the run's remaining deadline. Fetcher: 5s connect / 10s read / 15s total, 200KB body cap.
- **Malformed output:** JSON parse + Pydantic validation per task schema; **one JSON-repair retry** with a corrective prompt; persistent failure → `RunFailed`, never silent garbage. Usage row written per attempt (`success`/`invalid_output`/`failed`).
- **Provider failure:** `httpx.HTTPError` → `ModelProviderError` (type name only — no URL/key leakage). Verified live in prod container with Ollama unreachable: `ModelProviderError: ollama request failed: ConnectError`.
- **Honest degradation:** per-call failures are counted (`model_errors`); `model_health_note()` marks runs `partially_completed` with "model provider unavailable: all N call(s) failed; results are deterministic-only" — a dead provider cannot masquerade as AI success.
- **Budgets:** `max_model_calls` cap (≤50) enforced before every call; `BudgetExhausted` raised cleanly.
- **Brave connector:** fails closed — missing key → warning + `[]` (no fabrication); one retry on 429/5xx with 1.5s backoff; non-JSON → `[]` + warning; `trust_env=False`.
- **Fetcher/SSRF:** scheme+port allowlist, hostname denylist, DNS resolved-and-pinned to validated public IPs, per-redirect-hop revalidation, `trust_env=False`, safe URL recording.
- **Abstraction:** `get_provider(settings)` is the single selection point; business logic never references providers directly; `simulated=True` labels mock output.

## Live test results

- **Ollama unreachable (real):** prod api container → `host.docker.internal:11434` refused → clean `ModelProviderError`. Host Ollama was not running during this audit (`curl localhost:11434` empty), so **real inference could not be exercised** — credential/environment-blocked, not a defect.
- **Worker/job path:** real jobs executed through prod worker (see worker audit report).
- **Unit tests:** `test_stage6_fetcher.py`, `test_stage6_intelligence.py`, `test_workers.py`, `test_jobs.py` → **128 passed** (fetcher SSRF cases, provider contracts, orchestrator retry/budget paths).

## Credential-blocked / untested

- Ollama real inference (model not running on host; previously benchmarked in the Ollama audit — `qwen2.5-coder:7b` CPU-bound ~8.8 tok/s).
- Brave Search (no `UGA_BRAVE_SEARCH_API_KEY` configured → verified fail-closed path instead).
- `openai_compatible` provider (not configured).
- NVD/KEV live fetch (verified working in earlier session: 10 real CVEs + KEV feed).

## Defects found

**None.** No code changes made in this audit.

## Remaining limitations

1. **No provider health pre-check / circuit breaker** — each run discovers provider failure per-call; failures are recorded honestly but there is no proactive "provider down" status endpoint. Acceptable at current scale.
2. **Single retry only** for JSON repair and Brave 429/5xx — deliberate boundedness; transient Ollama slowness relies on the 300s timeout rather than retry.
3. **No fallback provider chain** — `UGA_MODEL_PROVIDER` selects one provider; if Ollama is down, runs degrade to deterministic results (by design, honestly labelled) rather than failing over. Preserved per requirements.
4. Ollama host dependency (`host.docker.internal`) breaks if Ollama isn't running — surfaced clearly via `model_health_note`, not silently.

## Addendum 2026-12-18 — SearXNG deployed as self-hosted search (replaces Brave as configured path)

Per owner direction, Brave Search was replaced by a **self-hosted SearXNG** instance — no API key required.

- **Connector:** pre-existing `searxng` connector in `app/intelligence/connectors.py` (~line 485) using `UGA_SEARXNG_BASE_URL`, JSON format (`format=json`).
- **Config:** `searxng_base_url` setting added in `app/core/config.py`; `.env.production` sets `UGA_RESEARCH_SEARCH_PROVIDER=searxng`, `UGA_PROSPECTING_SEARCH_PROVIDERS=searxng,nominatim,hn_algolia`, `UGA_SEARXNG_BASE_URL=http://searxng:8080`.
- **Deployment:** `searxng` service added to `docker-compose.prod.yml` (`searxng/searxng:latest`, internal-only, port not published to host).
- **Verified live:** JSON API returned 200 with 29 results; discovery run `ea30b676` executed queries across `searxng+nominatim+hn_algolia` — 46 results, 6 pages fetched, 0 provider errors (`stats_json.providers` per-provider breakdown in DB).
- **Prospect yield caveat (honest):** two live discovery runs persisted **0 prospects** despite healthy search:
  - `ea30b676` (max_queries=4): 46 results / 6 pages / 40 candidates — all `unidentified`/`article_only`.
  - `bfcff4e0` (max_queries=8, includes keyword queries "part-time jobs US", "student employment US"): 60+ results across all 3 providers, 0 errors — still 0 persisted; candidates were Wikipedia categories, Statista/IBISWorld directories, HN discussions, map POIs, and job postings.
  - Notable near-miss: "Retail | Fujitsu United States" (a real company page, fujitsu.com) was classified `unidentified` — the org-extraction classifier is too strict for generic B2B queries. Generic "industry + country" searches return directories/articles, not company homepages; yield requires either richer query terms, `use_model_enrichment` (LLM extraction — untested, Ollama availability dependent), or a structured company data source. Connector itself is fully verified: 0 provider errors, per-provider stats recorded.
- **Brave connector retained** in code (fail-closed without key) — not removed, per "do not remove existing integrations".

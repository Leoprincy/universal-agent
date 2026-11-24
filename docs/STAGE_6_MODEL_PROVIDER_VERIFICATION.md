# Stage 6 — Model Provider Verification

## Providers

| Provider | Status | Evidence |
|----------|--------|----------|
| `mock` | Verified (deterministic) | 22+17 dedicated tests; labelled `simulated=True` |
| `ollama` | **Live-verified** | Real inference run on `gemma3:4b` (see below) |
| `openai_compatible` | Code-complete, mocked contract tests only | No live endpoint available; no paid credentials used |

## Ollama live verification (2025-11-25)

Environment: local Ollama at `http://127.0.0.1:11434`, models `gemma3:4b`,
`qwen2.5-coder:7b`, `qwen3.5:9b`.

### Connectivity / health
- `GET /api/tags` lists installed models; provider selection validated.

### Inference
- Direct `complete()` probe: real completion returned in ~17s warm.
- **Full intelligence run** (`frenvi-demo` project, level 1, `gemma3:4b`,
  `json_mode` enabled): run `78871a33-…` → **succeeded** in 143s, 3 model calls,
  5 findings stored, usage records written with real token counts
  (e.g. synthesis: 202 prompt / 404 completion tokens, 58s).
- Opportunity step needed one repair retry (first response invalid JSON →
  bounded repair → `{"opportunities": []}`); demonstrates retry + usage
  accounting on a real model.

### Failure-path evidence (also live)
- `gemma3:4b` without `response_format` produced non-JSON twice → run failed
  cleanly at synthesis with `invalid_output` usage records (202/447 and
  219/377 tokens recorded). Failure is honest, diagnosable, and budget-bounded.
- `qwen3.5:9b` exceeded the 280s call timeout → `ReadTimeout` →
  `ModelProviderError` → run failed with `failed` usage record. Timeout path
  verified live.

### Fix applied
`OllamaProvider` now sends `response_format: {"type": "json_object"}`
(`json_mode=True`), which is what made the successful run possible.

## OpenAI-compatible provider

- Shares `_OpenAIStyleProvider` with Ollama (same request/response/usage path).
- Differences: arbitrary `UGA_OPENAI_COMPATIBLE_BASE_URL`, optional
  `UGA_OPENAI_COMPATIBLE_API_KEY` (`SecretStr`, sent as Bearer, never logged),
  `json_mode` off by default (not all compatible servers support it).
- Verified by contract/mocked tests only — **no live endpoint was available and
  no paid credentials were used**. Classified PARTIALLY CLOSED.

## Guarantees

- Credentials never in logs, exceptions, prompts, DB, or API responses
  (`SecretStr`; error messages carry status/type only).
- Provider + model name recorded on every run and every usage record.
- Usage records distinguish `provider_reported` tokens from `estimated`/`unpriced`.
- Timeout configurable via `UGA_MODEL_CALL_TIMEOUT_SECONDS` (default 30s;
  raised to 180s for local 4–9B models).

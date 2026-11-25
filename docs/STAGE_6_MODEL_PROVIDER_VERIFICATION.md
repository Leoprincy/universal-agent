# Stage 6 — Model Provider Verification

## Providers

| Provider | Status | Evidence |
|----------|--------|----------|
| `mock` | Verified (deterministic) | 22+17 dedicated tests; labelled `simulated=True` |
| `ollama` | **Live-verified** | Real inference run on `gemma3:4b` (see below) |
| `openai_compatible` | **Live-verified** | Real inference against Ollama's `/v1` OpenAI-compatible endpoint (see below) |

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

## OpenAI-compatible provider — live verified (2025-11-25)

Verified against Ollama's OpenAI-compatible `/v1` endpoint
(`UGA_OPENAI_COMPATIBLE_BASE_URL=http://127.0.0.1:11434/v1`, model
`gemma3:4b`) — a genuine OpenAI-compatible server, no paid account required.

Live evidence:
- Real `POST /v1/chat/completions` request with Bearer auth path exercised
  (no key configured → header omitted; `SecretStr` handling unchanged).
- Real model response in ~15s with **provider-reported token usage**
  (52 prompt / 14 completion tokens recorded on the usage record).
- JSON-mode structured output: `response_format={"type":"json_object"}`
  accepted by the endpoint; parsed output validated against the step schema.
- Provider/model identity recorded (`openai_compatible` / `gemma3:4b`).

- Shares `_OpenAIStyleProvider` with Ollama (same request/response/usage path).
- Differences: arbitrary `UGA_OPENAI_COMPATIBLE_BASE_URL`, optional
  `UGA_OPENAI_COMPATIBLE_API_KEY` (`SecretStr`, sent as Bearer, never logged),
  `json_mode` configurable per call.
- Contract/mocked tests continue to cover error paths (HTTP errors, invalid
  JSON, timeouts, retries) that a single happy-path live call cannot.

## Guarantees

- Credentials never in logs, exceptions, prompts, DB, or API responses
  (`SecretStr`; error messages carry status/type only).
- Provider + model name recorded on every run and every usage record.
- Usage records distinguish `provider_reported` tokens from `estimated`/`unpriced`.
- Timeout configurable via `UGA_MODEL_CALL_TIMEOUT_SECONDS` (default 30s;
  raised to 180s for local 4–9B models).

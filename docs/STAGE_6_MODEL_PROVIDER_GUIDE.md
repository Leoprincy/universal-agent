# Stage 6 — Model Provider Guide

## Selection

`UGA_MODEL_PROVIDER` ∈ `mock` | `ollama` | `openai_compatible` (default `mock`).
Selection happens once per call via `get_provider(settings)`; business logic never names
a provider.

## Providers

### mock (default)

Deterministic canned payloads per task (`research_synthesis`, `opportunity_generation`,
`strategy_draft`). Offline, zero-cost, reproducible — used by the entire test suite and
safe for development/dry runs. Every artifact it produces is stamped
`simulated=True` / `provenance=mock_simulated`.

### ollama

Local Ollama server. Requires:

```
UGA_MODEL_PROVIDER=ollama
UGA_OLLAMA_URL=http://127.0.0.1:11434
UGA_OLLAMA_MODEL=<model-tag>
```

Uses Ollama's OpenAI-compatible endpoint (`{url}/v1/chat/completions`). No API key.
Model choice is the operator's responsibility — pick one that fits local hardware; UGA
does not download models. A 30s per-call timeout applies; a missing model surfaces as a
provider error → run `failed` (safe, retryable via job attempts).

### openai_compatible

Any OpenAI-compatible chat-completions API:

```
UGA_MODEL_PROVIDER=openai_compatible
UGA_OPENAI_COMPATIBLE_BASE_URL=https://example.com/v1
UGA_OPENAI_COMPATIBLE_MODEL=<model>
UGA_OPENAI_COMPATIBLE_API_KEY=<secret>   # optional, SecretStr, never logged
```

## Contracts & failure handling

All providers return raw text; the intelligence layer parses JSON and validates against
the task's pydantic contract (`contracts.TASK_SCHEMAS`). On `JSONDecodeError` or
`ValidationError` the prompt is retried once with a repair instruction, then the run
fails. Provider HTTP errors, timeouts, and malformed envelopes raise `ModelProviderError`
→ step fails → run `failed` with the error stored.

Provider/model names and token usage (when the API returns it) are recorded on the run
row (`provider`, `model`, `model_calls_used`).

## Task-specific selection

`get_provider(settings, task)` accepts a task argument reserved for future per-task model
routing (e.g. cheap model for synthesis, stronger for strategy). Not yet implemented —
documented so the seam is explicit.

## Testing without paid APIs

The full test suite runs on `mock`. Live-provider verification is a manual step:
point `UGA_MODEL_PROVIDER` at Ollama and create a run via the API; inspect the run's
`provider`/`model` fields and knowledge provenance (`model_hypothesis`, never `verified`).

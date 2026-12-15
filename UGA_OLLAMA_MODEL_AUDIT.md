# UGA Ollama Model Performance & Resource Optimization Audit

**Date:** 2026-12-13
**Config:** `UGA_MODEL_PROVIDER=ollama`, `UGA_OLLAMA_URL=http://localhost:11434`, `UGA_OLLAMA_MODEL=qwen2.5-coder:7b`
**No config changes made.**

---

## 1. Hardware

| Resource | Spec |
|---|---|
| RAM | 15.4 GB |
| GPU | NVIDIA RTX 3050 Laptop, **4 GB VRAM** |
| CPU | (multi-core, inference fallback) |

## 2. Current model: qwen2.5-coder:7b (4.7 GB)

| Metric | Measured |
|---|---|
| Inference device | **CPU** (model 4.7 GB > 4 GB VRAM; `ollama ps` shows 0 GB VRAM resident during idle, GPU util 0%) |
| Load time | ~10.3 s |
| Token generation | **8.8 tok/s** |
| Total response (60-token JSON task) | ~13.2 s |
| JSON reliability | Valid JSON returned (`{"score":20,"reason":"Lacks website"}`) |
| RAM | model ~4.7 GB resident + Ollama overhead on 15.4 GB system — leaves ~10 GB for OS/DB/Redis/backend |

**Bottleneck:** the 7b model does not fit in 4 GB VRAM, so every UGA intelligence/decision/learning call runs on CPU at <9 tok/s. Prior sessions already hit `httpx.ReadTimeout` at the synthesis step — consistent with CPU-bound generation on long prompts.

## 3. Installed alternatives (identical bounded JSON task)

| Model | Size | tok/s | Load | JSON valid | Notes |
|---|---|---|---|---|---|
| qwen2.5-coder:7b (current) | 4.7 GB | 8.8 | 10.3 s | ✅ | CPU-only; coder-tuned, strong structured output |
| **gemma3:4b** | 3.4 GB | **15.5** | 12.8 s | ✅ | ~1 GB VRAM offload observed; ~76% faster generation |
| qwen3.5:9b | 6.6 GB | — | — | — | Larger than current; strictly worse fit for 4 GB VRAM — **rejected** |
| qwen2.5-coder:3b | ~2 GB | not installed | — | — | Not present; would need `ollama pull` (~2 GB download). Same coder family as current → lowest capability-loss candidate if pulled and tested |

## 4. Recommendation

**Primary recommendation: `gemma3:4b`** — measurably faster (15.5 vs 8.8 tok/s, ~1.8×), partially GPU-offloaded, valid JSON on the test task, and already installed (zero download). Expected effect: intelligence/decision/learning calls roughly **1.5–1.8× faster**, materially fewer timeout risks on long synthesis prompts.

**Capability-loss caveat (honest):** gemma3 is a general model, not coder-tuned. UGA prompts are structured JSON extraction/scoring/classification — well within a 4b model's ability — but reasoning-heavy steps (boundary loophole analysis, strategy generation) may show some quality drop vs qwen2.5-coder. This must be validated on real UGA workloads before switching.

**Alternative:** pull `qwen2.5-coder:3b` (~2 GB) — same family/tuning as current, likely fastest option and smallest capability delta, but unverified until benchmarked.

## 5. Per-task configurability

UGA's provider abstraction already reads `UGA_OLLAMA_MODEL` globally. A per-task model map (e.g., fast 4b for scoring/classification, 7b for deep reasoning) is a reasonable future enhancement — but only after A/B testing on real workloads, since task-level quality differences are unmeasured.

## 6. Suggested next step (not executed)

1. `ollama pull qwen2.5-coder:3b`
2. Run identical UGA workload prompts (research analysis, lead scoring, opportunity scoring, strategy generation, growth decision, JSON extraction) through 7b vs 3b vs gemma3:4b
3. Compare JSON validity rate, reasoning quality, latency, timeouts
4. Only then change `UGA_OLLAMA_MODEL`

**Status:** audit complete; no production change recommended yet pending step-2 workload benchmarks.

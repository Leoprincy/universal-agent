"""Replaceable model-provider abstraction (Stage 6).

Providers are selected by configuration (`UGA_MODEL_PROVIDER`) and never
referenced by business logic directly. All providers return raw text;
the intelligence layer validates structured output itself, so provider
swap cannot change contracts.

Supported providers:
- ``mock`` — deterministic, offline, zero-cost. Clearly labelled
  ``simulated=True``; used for tests, development, and dry runs.
- ``ollama`` — local Ollama server (OpenAI-compatible chat endpoint).
- ``openai_compatible`` — any OpenAI-compatible HTTP API.

Credentials come from settings (SecretStr) and are never logged.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)

DEFAULT_CALL_TIMEOUT = 30.0
MAX_RESPONSE_CHARS = 32_000


@dataclass
class ModelResponse:
    text: str
    provider: str
    model: str
    simulated: bool = False
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    raw: dict[str, Any] = field(default_factory=dict)


class ModelProviderError(Exception):
    """Provider unavailable, timed out, or returned an unusable response."""


class ModelProvider(Protocol):
    name: str

    async def complete(
        self,
        *,
        task: str,
        system: str,
        user: str,
        max_tokens: int = 2048,
        timeout: float | None = None,
    ) -> ModelResponse: ...


# ── deterministic mock ────────────────────────────────────────────────────

# Task-keyed canned payloads. Deterministic so tests and dry runs are
# reproducible. Content is obviously synthetic.

_MOCK_PAYLOADS: dict[str, dict[str, Any]] = {
    "research_synthesis": {
        "findings": [
            {
                "kind": "customer",
                "title": "Mock: job seekers abandon applications without status updates",
                "content": "Simulated research finding: candidates report uncertainty "
                           "about application status as a top friction point.",
                "confidence": 0.55,
                "source_ref": "mock-provider",
            },
            {
                "kind": "market",
                "title": "Mock: part-time job demand is geographically concentrated",
                "content": "Simulated research finding: hourly-work demand clusters "
                           "in urban campuses and retail corridors.",
                "confidence": 0.5,
                "source_ref": "mock-provider",
            },
            {
                "kind": "competitor",
                "title": "Mock: incumbent job boards optimize for full-time listings",
                "content": "Simulated research finding: mainstream boards deprioritize "
                           "short-shift and same-day work.",
                "confidence": 0.5,
                "source_ref": "mock-provider",
            },
        ]
    },
    "opportunity_generation": {
        "opportunities": [
            {
                "title": "Mock: same-day shift alerts for urgent hourly roles",
                "problem_statement": "Job seekers miss short-notice shifts.",
                "hypothesis": "Push alerts for same-day openings will lift applications.",
                "proposed_mechanism": "Geofenced notification when nearby urgent shifts post.",
                "target_audience": "Students seeking part-time work",
                "category": "acquisition",
                "estimated_impact": "medium",
                "estimated_effort": "medium",
                "confidence_score": 0.55,
                "validation_method": "Run a 2-week pilot measuring alert→application rate.",
                "evidence_refs": ["mock-provider"],
                "dependencies": ["push notification infrastructure", "user opt-in"],
                "risks": ["alert fatigue", "low opt-in rate"],
                "suggested_next_action": "Draft pilot plan and success thresholds.",
                "unsupported_assumptions": ["assumes users want real-time alerts"],
            },
            {
                "title": "Mock: employer self-serve shift posting wizard",
                "problem_statement": "Small employers post inconsistently or not at all.",
                "hypothesis": "A 3-step posting flow increases active job supply.",
                "proposed_mechanism": "Guided wizard with templates for common shift types.",
                "target_audience": "Local retail and food-service employers",
                "category": "activation",
                "estimated_impact": "high",
                "estimated_effort": "low",
                "confidence_score": 0.6,
                "validation_method": "Track wizard completion and first-post rate.",
                "evidence_refs": ["mock-provider"],
                "dependencies": ["employer onboarding flow", "job template data"],
                "risks": ["employer drop-off mid-wizard"],
                "suggested_next_action": "Prototype the 3-step wizard.",
                "unsupported_assumptions": ["assumes employers prefer self-serve"],
            },
        ]
    },
    "strategy_draft": {
        "name": "Mock: Campus-first hourly growth",
        "description": "Simulated strategy draft generated by the mock provider.",
        "strategic_vision": "Become the default same-day hourly-work app on campuses.",
        "target_audience": "University students and local hourly employers",
        "time_horizon": "90 days",
        "kpis": ["weekly active job seekers", "posted shifts/week", "alert opt-in rate"],
        "milestones": ["Week 2: pilot campus onboarding", "Week 6: first employer cohort",
                       "Week 12: measure retention vs baseline"],
        "success_criteria": "20% lift in weekly applications from pilot segment",
        "failure_conditions": "Alert opt-in <5% after 2 weeks",
        "value_proposition": "The fastest way for students to find same-day part-time work.",
        "channels": ["campus ambassadors", "app-store optimization", "referral loop"],
        "baseline": "No measured baseline — planning assumptions only.",
        "resource_assumptions": "No budget authorized; pilot uses existing channels.",
        "proposed_actions": [
            {"action": "Draft campus ambassador outreach plan",
             "requires_approval": True,
             "reason": "External contact — always requires approval"},
        ],
        "budget_assumptions": "None — planning only; no spend authorized.",
    },
}


class MockProvider:
    """Deterministic offline provider. Output is simulated, never real
    research or model inference."""

    name = "mock"

    async def complete(
        self,
        *,
        task: str,
        system: str,
        user: str,
        max_tokens: int = 2048,
        timeout: float | None = None,
    ) -> ModelResponse:
        payload = _MOCK_PAYLOADS.get(task, {"findings": []})
        return ModelResponse(
            text=json.dumps(payload),
            provider=self.name,
            model="mock-deterministic-v1",
            simulated=True,
            prompt_tokens=len(system) // 4 + len(user) // 4,
            completion_tokens=len(json.dumps(payload)) // 4,
        )


# ── HTTP providers ────────────────────────────────────────────────────────


class _OpenAIStyleProvider:
    """Shared logic for Ollama (/api/chat) and OpenAI-compatible (/chat/completions)."""

    def __init__(self, name: str, base_url: str, model: str,
                 api_key: str | None = None,
                 timeout: float = DEFAULT_CALL_TIMEOUT,
                 json_mode: bool = False) -> None:
        self.name = name
        self._base = base_url.rstrip("/")
        self._model = model
        self._api_key = api_key
        self._timeout = timeout
        self._json_mode = json_mode

    async def complete(
        self,
        *,
        task: str,
        system: str,
        user: str,
        max_tokens: int = 2048,
        timeout: float | None = None,
    ) -> ModelResponse:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        body = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.2,
            "stream": False,
        }
        if self._json_mode:
            body["response_format"] = {"type": "json_object"}
        # A caller-supplied timeout (e.g. the run's remaining deadline)
        # tightens — never loosens — the configured per-call bound.
        eff_timeout = self._timeout
        if timeout is not None:
            eff_timeout = min(self._timeout, max(0.001, timeout))
        try:
            async with httpx.AsyncClient(timeout=eff_timeout) as client:
                resp = await client.post(
                    f"{self._base}/chat/completions", json=body, headers=headers
                )
        except httpx.HTTPError as exc:
            raise ModelProviderError(
                f"{self.name} request failed: {type(exc).__name__}"
            ) from exc
        if resp.status_code != 200:
            raise ModelProviderError(
                f"{self.name} returned HTTP {resp.status_code}"
            )
        try:
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError) as exc:
            raise ModelProviderError(
                f"{self.name} returned malformed response"
            ) from exc
        usage = data.get("usage") or {}
        return ModelResponse(
            text=str(text)[:MAX_RESPONSE_CHARS],
            provider=self.name,
            model=str(data.get("model") or self._model),
            simulated=False,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
        )


class OllamaProvider(_OpenAIStyleProvider):
    """Local Ollama via its OpenAI-compatible endpoint."""

    def __init__(self, base_url: str, model: str,
                 timeout: float = DEFAULT_CALL_TIMEOUT) -> None:
        # Ollama exposes /v1/chat/completions for OpenAI compatibility.
        # json_mode constrains output to JSON where the server supports it.
        super().__init__("ollama", f"{base_url.rstrip('/')}/v1", model,
                         timeout=timeout, json_mode=True)


class OpenAICompatibleProvider(_OpenAIStyleProvider):
    def __init__(self, base_url: str, model: str, api_key: str | None,
                 timeout: float = DEFAULT_CALL_TIMEOUT) -> None:
        super().__init__("openai_compatible", base_url, model, api_key,
                         timeout=timeout)


def get_provider(settings: Settings, task: str | None = None) -> ModelProvider:
    """Select the configured provider. Task-specific overrides are not yet
    used; the hook exists for future per-task model selection."""
    name = settings.model_provider
    if name == "mock":
        return MockProvider()
    timeout = getattr(settings, "model_call_timeout_seconds",
                      DEFAULT_CALL_TIMEOUT)
    if name == "ollama":
        if not settings.ollama_url or not settings.ollama_model:
            raise ModelProviderError(
                "ollama provider requires UGA_OLLAMA_URL and UGA_OLLAMA_MODEL"
            )
        return OllamaProvider(settings.ollama_url, settings.ollama_model,
                              timeout=timeout)
    if name == "openai_compatible":
        if not settings.openai_compatible_base_url or not settings.openai_compatible_model:
            raise ModelProviderError(
                "openai_compatible provider requires UGA_OPENAI_COMPATIBLE_BASE_URL "
                "and UGA_OPENAI_COMPATIBLE_MODEL"
            )
        key = (
            settings.openai_compatible_api_key.get_secret_value()
            if settings.openai_compatible_api_key else None
        )
        return OpenAICompatibleProvider(
            settings.openai_compatible_base_url,
            settings.openai_compatible_model,
            key,
            timeout=timeout,
        )
    raise ModelProviderError(f"Unknown UGA_MODEL_PROVIDER '{name}'")

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Source checkout: apps/backend/app/core/config.py → repo root is parents[4].
# In containers/installed packages the path is shallower, so parents[4]
# overflows — walk up for the nearest .env instead, else fall back to a
# nonexistent path so only real environment variables are used.
_here = Path(__file__).resolve()
REPOSITORY_ENV_FILE = next(
    (p / ".env" for p in _here.parents if (p / ".env").is_file()),
    _here.parents[-1] / ".env",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="UGA_",
        env_file=REPOSITORY_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Universal Autonomous Growth Agent"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "staging", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    database_url: SecretStr | None = None
    redis_url: SecretStr | None = None
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    api_v1_prefix: str = "/api/v1"
    api_key: SecretStr | None = None
    workspace_owner: str = "default"
    credential_encryption_key: SecretStr | None = None
    approval_ttl_seconds: int = Field(default=86400, gt=0)
    db_pool_size: int = Field(default=10, ge=1)
    db_max_overflow: int = Field(default=10, ge=0)
    db_pool_timeout: float = Field(default=5.0, gt=0)

    # ── Stage 6 intelligence ────────────────────────────────────────────
    # Model provider: mock | ollama | openai_compatible. Default is the
    # local Ollama provider — all inference stays on-device. Mock is
    # reserved for tests and explicit dev scenarios (UGA_MODEL_PROVIDER
    # =mock); openai_compatible exists for optional future providers.
    model_provider: Literal["mock", "ollama", "openai_compatible"] = "ollama"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str | None = None
    openai_compatible_base_url: str | None = None
    openai_compatible_model: str | None = None
    openai_compatible_api_key: SecretStr | None = None
    # Highest autonomy level a run may request. Levels 0-2 are implemented
    # (observe / recommend / plan); 3-4 are reserved for future stages.
    max_autonomy_level: int = Field(default=2, ge=0, le=2)
    intelligence_max_model_calls: int = Field(default=6, ge=1, le=50)
    intelligence_max_run_seconds: int = Field(default=300, ge=10)
    model_call_timeout_seconds: float = Field(default=300.0, gt=0, le=600)
    # Research connectors: none | mock_search | duckduckgo_lite | hn_algolia |
    # brave. Live connectors are opt-in; default is fully offline.
    research_search_provider: Literal[
        "none", "mock_search", "duckduckgo_lite", "hn_algolia", "brave",
        "searxng",
    ] = "none"
    # Self-hosted SearXNG instance (JSON API enabled). No credential needed.
    searxng_base_url: str | None = None
    research_max_results: int = Field(default=3, ge=1, le=10)
    # Multi-query research mission controls.
    research_max_queries: int = Field(default=4, ge=1, le=8)
    research_search_count: int = Field(default=5, ge=1, le=20)
    research_max_pages: int = Field(default=4, ge=0, le=10)
    research_max_evidence_records: int = Field(default=8, ge=0, le=25)
    # Brave Search API (https://brave.com/search/api/) — the only connector
    # that requires a credential. Read from env; never logged or exposed.
    brave_search_api_key: SecretStr | None = None
    brave_search_api_url: str = (
        "https://api.search.brave.com/res/v1/web/search"
    )
    # Prospect discovery provider chain (comma-separated connector names).
    # Empty = profile-aware auto selection (brave->nominatim->hn_algolia).
    prospecting_search_providers: str = ""
    # Knowledge freshness: external observations and model output expire
    # after this many days; user-provided facts do not auto-expire.
    knowledge_ttl_days: int = Field(default=30, ge=1, le=3650)
    # NVD API key (optional) — raises the unauthenticated rate limit.
    # Read from env UGA_NVD_API_KEY; never logged or exposed.
    nvd_api_key: SecretStr | None = None
    # Vulnerability feed tuning.
    vuln_nvd_min_interval_seconds: float = Field(default=6.5, ge=0)
    vuln_feed_timeout_seconds: float = Field(default=20.0, ge=1, le=120)
    # Security configuration assessment (Stage 14.4) tuning.
    security_config_timeout_seconds: float = Field(default=10.0, ge=1, le=60)
    security_config_delay_seconds: float = Field(default=0.5, ge=0, le=30)
    # Threat-intelligence feeds (Stage 14.5) tuning.
    threat_feed_timeout_seconds: float = Field(default=20.0, ge=1, le=120)
    # abuse.ch API key (URLhaus/ThreatFox). Optional — feeds that need
    # it are skipped honestly when unset. Read from UGA_URLHAUS_API_KEY.
    urlhaus_api_key: SecretStr | None = None

    # ── Stage 22: Conversational Outreach ──────────────────────────────
    # IMAP inbox polling for reply reading. All optional — when unset the
    # poll job reports "not_configured" and does nothing. Credentials are
    # SecretStr, env-only, never logged.
    imap_host: str | None = None
    imap_port: int = Field(default=993, ge=1, le=65535)
    imap_user: str | None = None
    imap_password: SecretStr | None = None
    imap_use_ssl: bool = True
    imap_mailbox: str = "INBOX"
    # Dedicated folder polled for replies (created/selected if present).
    imap_folder: str = "UGA"
    imap_poll_interval_seconds: int = Field(default=300, ge=30, le=86400)
    imap_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    # Max raw message size accepted for parsing (bytes).
    outreach_max_message_bytes: int = Field(default=512_000, ge=1024)
    # Max extracted plain-text body kept (chars).
    outreach_max_body_chars: int = Field(default=100_000, ge=1000)
    # Per-project outbound reply send limits (defaults; overridable per
    # project via metadata.outreach.limits).
    outreach_max_sends_per_hour: int = Field(default=20, ge=1, le=10000)
    outreach_max_sends_per_day: int = Field(default=100, ge=1, le=100000)
    outreach_max_sends_per_domain_per_day: int = Field(default=10, ge=1, le=10000)
    # Minimum seconds between automated outbound sends per project, plus
    # random jitter up to this many extra seconds.
    outreach_send_spacing_seconds: float = Field(default=5.0, ge=0, le=3600)
    outreach_send_jitter_seconds: float = Field(default=5.0, ge=0, le=3600)
    # Auto-reply policy defaults (per-project metadata.outreach may
    # override): max automatic replies per thread, minimum delay between
    # automatic replies, and the confidence needed for auto_low_risk sends.
    outreach_max_auto_replies: int = Field(default=3, ge=1, le=20)
    outreach_min_reply_delay_seconds: int = Field(default=300, ge=0, le=86400)
    outreach_auto_confidence_threshold: float = Field(default=0.80, ge=0.0, le=1.0)
    # Supervised live-test guard: comma-separated recipient addresses that
    # are the ONLY allowed outbound targets while set. Empty = no
    # restriction. Enforced in check_send_limits for both campaign sends
    # and conversation replies.
    outreach_test_allowlist: str = ""
    # Local-model refinement of 'other'-classified replies (Ollama few-
    # shot). Deterministic rules always run first; the model only
    # re-classifies the honest fallback. Disabled in tests.
    outreach_reply_model_enabled: bool = True
    # Optional humanizer pass: system-composed reply drafts get a second
    # model rewrite to remove AI/template tells. Fails open to the
    # deterministic draft on any error or unsafe rewrite.
    outreach_humanize: bool = False
    # SMS channel stub — config schema only (India DLT fields). No
    # provider is implemented; sends fail closed with "not_configured".
    sms_sender_id: str | None = None
    sms_template_id: str | None = None
    sms_entity_id: str | None = None
    sms_api_url: str | None = None
    sms_api_key: SecretStr | None = None

    # Google Maps prospect discovery — shells out to the external
    # gosom/google-maps-scraper tool (MIT). auto = docker when the CLI
    # is reachable else a local binary; off disables entirely.
    maps_scraper_mode: str = "auto"
    maps_scraper_bin: str | None = None
    maps_scraper_image: str = "gosom/google-maps-scraper:latest"
    maps_scraper_workdir: str | None = None
    # Named docker volume shared between the worker and spawned scraper
    # containers (mounted at /work on both sides).
    maps_scraper_docker_volume: str = "uga-maps-work"
    # Named volume caching Playwright/Chromium for spawned scrapers.
    maps_scraper_playwright_volume: str = "uga-maps-playwright"
    maps_scraper_timeout_seconds: int = Field(default=900, ge=60, le=7200)
    maps_scraper_max_queries: int = Field(default=10, ge=1, le=50)

    # Stage 23 Agent Workspace: local file sandbox. Read-only mount by
    # default; a writable "outputs" subfolder holds agent-generated files.
    workspace_dir: str | None = None
    workspace_max_file_bytes: int = Field(default=2_000_000, ge=1024)
    workspace_max_read_chars: int = Field(default=50_000, ge=1000)
    workspace_allowed_extensions: str = (
        ".txt,.md,.csv,.json,.pdf,.docx,.py,.ts,.tsx,.js,.jsx,.yaml,.yml,"
        ".html,.css,.sql,.log")

    # ── Stage 15: Portfolio & transfer constants ──────────────────────
    # Pattern clustering similarity threshold (Jaccard).
    pattern_similarity_threshold: float = Field(default=0.25, ge=0.0, le=1.0)
    # Strategy transfer minimum suitability score.
    transfer_min_suitability: float = Field(default=0.35, ge=0.0, le=1.0)
    # Strategy transfer incompatibility cap.
    transfer_incompatibility_cap: float = Field(default=0.34, ge=0.0, le=1.0)
    # Decision scoring weights (must sum to 1.0).
    decision_weight_evidence_quality: float = Field(default=0.18, ge=0.0, le=1.0)
    decision_weight_validation: float = Field(default=0.15, ge=0.0, le=1.0)
    decision_weight_feasibility: float = Field(default=0.15, ge=0.0, le=1.0)
    decision_weight_impact: float = Field(default=0.10, ge=0.0, le=1.0)
    decision_weight_effort: float = Field(default=0.05, ge=0.0, le=1.0)
    decision_weight_strategic: float = Field(default=0.12, ge=0.0, le=1.0)
    decision_weight_confidence: float = Field(default=0.10, ge=0.0, le=1.0)
    decision_weight_risk: float = Field(default=0.15, ge=0.0, le=1.0)
    # Validation scoring weights.
    validation_weight_credible_ratio: float = Field(default=0.45, ge=0.0, le=1.0)
    validation_weight_fresh_ratio: float = Field(default=0.25, ge=0.0, le=1.0)
    validation_weight_independence_ratio: float = Field(default=0.30, ge=0.0, le=1.0)
    validation_weight_duplicate_penalty: float = Field(default=0.20, ge=0.0, le=1.0)
    validation_weight_contradiction_penalty: float = Field(default=0.35, ge=0.0, le=1.0)
    # Research opportunity scoring weights.
    research_cost_score_low: float = Field(default=0.90, ge=0.0, le=1.0)
    research_cost_score_medium: float = Field(default=0.55, ge=0.0, le=1.0)
    research_cost_score_high: float = Field(default=0.25, ge=0.0, le=1.0)
    research_weight_potential_impact: float = Field(default=0.25, ge=0.0, le=1.0)
    research_weight_evidence_strength: float = Field(default=0.25, ge=0.0, le=1.0)
    research_weight_feasibility: float = Field(default=0.15, ge=0.0, le=1.0)
    research_weight_cost_effort: float = Field(default=0.15, ge=0.0, le=1.0)
    research_weight_time_to_validate: float = Field(default=0.10, ge=0.0, le=1.0)
    research_weight_risk: float = Field(default=0.10, ge=0.0, le=1.0)
    # Research score mappings
    research_impact_score_low: float = Field(default=0.30, ge=0.0, le=1.0)
    research_impact_score_medium: float = Field(default=0.60, ge=0.0, le=1.0)
    research_impact_score_high: float = Field(default=0.85, ge=0.0, le=1.0)
    research_impact_score_critical: float = Field(default=1.00, ge=0.0, le=1.0)
    research_effort_score_low: float = Field(default=1.00, ge=0.0, le=1.0)
    research_effort_score_medium: float = Field(default=0.60, ge=0.0, le=1.0)
    research_effort_score_high: float = Field(default=0.30, ge=0.0, le=1.0)
    research_validate_score_days: float = Field(default=0.90, ge=0.0, le=1.0)
    research_validate_score_weeks: float = Field(default=0.60, ge=0.0, le=1.0)
    research_validate_score_months: float = Field(default=0.30, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _require_api_key_outside_development(self):
        """Only explicit local development may run without an API key.

        Every other environment — including `test` and `staging` — must
        configure UGA_API_KEY so a misconfigured deployment cannot silently
        serve unauthenticated traffic.
        """
        if self.environment != "development" and not (
            self.api_key and self.api_key.get_secret_value()
        ):
            raise ValueError(
                "UGA_API_KEY must be configured when UGA_ENVIRONMENT is "
                f"'{self.environment}'. Refusing to start without "
                "authentication."
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

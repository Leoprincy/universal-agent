# Remediation 01 — Security Review Follow-up

Follow-up to `REMEDIATION_01_AUTHENTICATION.md` (commit `616d427`). Addresses
five review points before Stage 1 acceptance. No Stage 2 work performed.

## 1. Environment authentication policy — tightened

**Before:** `development` **and** `test` were exempt from the API-key
requirement — a `UGA_ENVIRONMENT=test` deployment would have run
unauthenticated.

**After:** only `environment == "development"` may operate without
`UGA_API_KEY`. `test`, `staging`, and `production` (and any future env value)
all require a configured key or `Settings()` raises `ValidationError` at
startup. `staging` was added to the `environment` Literal so it is a valid,
key-requiring environment rather than a rejected value.

**Test adaptation:** the 8 API test modules that build `Settings(environment=
"test")` now pass a test-only dummy key (`api_key="test-only-dummy-key"`) and
every `AsyncClient` sends `X-API-Key: test-only-dummy-key`. No production
rule was weakened; the dummy value is a literal in test files only.

New/updated tests (`test_auth_hardening.py`, `test_config.py`):

- development without key → permitted; with key → permitted
- test / staging / production without key → **rejected** (parametrized)
- test / staging / production with valid key → accepted (parametrized)
- empty-string key → rejected
- unknown environment (`qa`) → rejected by Literal validation

## 2. API documentation exposure — gated by environment

`create_app` now sets `docs_url`/`redoc_url`/`openapi_url` to `None` unless
`environment == "development"`. In test/staging/production, `/docs`,
`/redoc`, and `/openapi.json` return 404. Tests verify both directions.

CORS `allow_headers` now includes `X-API-Key` so a keyed browser client can
authenticate; origins remain the explicit localhost defaults — no wildcard.

**Public endpoint review:**

- `GET /api/v1/health` — exposes only component status strings
  (`connected`/`not_configured`/`unavailable`), an overall
  `healthy`/`degraded` flag, and job-queue depth count. No URLs, credentials,
  hostnames, or configuration values. Retained public for orchestrator
  liveness probes — minimal operational information.
- `GET /api/v1/system/info` — exposes app name, version, and environment
  string only (verified `SystemInfoResponse` schema and route). No secrets
  or infrastructure details. Retained public; the `environment` field is
  non-sensitive deployment metadata.

## 3. Credential encryption — verified, tests strengthened

Inspection of `app/integrations/codec.py` and `app/services/integration.py`:

- Fernet (AES-128-CBC + HMAC) encryption before persistence; only
  `ciphertext` + `key_version` stored — the key is never stored alongside.
- `CredentialCodec` fails closed: missing key → `CredentialConfigError`;
  malformed key → `CredentialConfigError`; undecryptable ciphertext →
  `CredentialConfigError`. `set_credential` maps this to a 503
  `credential_store_unavailable` — no plaintext fallback.
- Decryption occurs only inside `execute()` at dispatch time;
  `has_credential` and all API responses expose only a boolean.
- Existing stored credentials remain compatible: `key_version` column
  supports future rotation; roundtrip test added.

New tests (`TestCodecFailures`, `TestApprovalBoundariesFollowup`):
missing/malformed/wrong-key failures, encrypt→decrypt roundtrip, and a
plaintext-marker scan proving the secret appears in **no** event detail,
call log, result JSON, or ciphertext column.

## 4. Approval boundary — verified, gaps tested

`IntegrationService.execute()` is the single execution path and requires
`status == "approved"` under a `SELECT … FOR UPDATE` row lock; it re-checks
approval TTL, provider enablement, and rate limit at dispatch. All queries
are `project_id`-scoped.

New tests prove:

- approved → cancelled (revoked) action **cannot** execute
- rejected action can be neither re-approved nor executed
- an approval in project A cannot be used to execute under project B
  (cross-project `execute`/`approve` → `NotFoundError`)
- no registered worker job handler can reach the integration path
  (registry contains no integration job type/handler module)
- audit events record submitted/approved/executing/succeeded/failed with
  actor attribution (existing lifecycle test asserts the sequence)

## 5. Verification

- Full backend suite: **see counts below** (run with
  `UGA_TEST_DATABASE_URL` → `universal_growth_test`; Phase 8 E2E included).
- Files modified: `app/core/config.py`, `app/main.py`,
  `tests/test_config.py`, `tests/test_auth_hardening.py`,
  `tests/test_integrations.py`, plus `api_key`/`X-API-Key` header additions
  in `test_app.py`, `test_experiments.py`, `test_integrations_api.py`,
  `test_jobs.py`, `test_phase4_api.py`, `test_phase5_api.py`,
  `test_projects_api.py`.

## Remaining security limitations

- Single shared API key; no per-user identity, rotation, or rate limiting
  on auth failures.
- `environment` is a self-declared config value — protection relies on
  correct deployment configuration (documented in `.env.example`).
- `/health` and `/system/info` remain unauthenticated by design (see §2).
- Approval is single-actor: the approver identity is recorded but there is
  no separation-of-duties rule preventing the same actor from approving
  and executing.

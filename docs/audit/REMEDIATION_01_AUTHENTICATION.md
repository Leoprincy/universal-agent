# Remediation 01 — Production Authentication Hardening

## Original finding

`SECURITY_AUDIT.md` (audit, Medium): API-key authentication was optional. With
`UGA_API_KEY` unset, `get_current_identity` returned an unauthenticated
`AuthIdentity` for every request — an open deployment if the environment
variable was forgotten.

## Root cause

`app/api/dependencies.py::get_current_identity` treated "no key configured" as
"no authentication required" rather than as a configuration error. There was
no environment-dependent policy and no startup validation.

## Files changed

- `app/core/config.py` — added `model_validator` enforcing `UGA_API_KEY` for
  every environment other than `development`/`test`; raises `ValidationError`
  at `Settings()` construction (i.e., at application startup) with a clear
  message naming `UGA_API_KEY`/`UGA_ENVIRONMENT`. No secret value is included
  in the error.
- `app/api/dependencies.py` — replaced `!=` string comparison with
  `hmac.compare_digest` (constant-time). Error message unchanged
  (`"Invalid or missing API key"`) and contains no key material.
- `.env.example` — documents that `UGA_API_KEY` is **required** outside
  development/test, with generation guidance and a placeholder only.
- `tests/test_auth_hardening.py` — new, 13 tests (see below).

No routes, schemas, migrations, or authorization logic were modified.

## Security design

- **Environment-dependent policy:** `Settings.environment` is a
  `Literal["development","test","production"]`. The validator rejects startup
  when `environment` is not in `{development, test}` and `api_key` is unset or
  empty. `development` and `test` remain usable without a key — they are
  local/non-serving environments; this preserves the existing dev workflow
  and the 292-test suite (which runs under `environment="test"`).
- **Constant-time comparison:** `hmac.compare_digest` on the presented key
  vs. the configured key, applied to both `Authorization: Bearer` and
  `X-API-Key` header paths.
- **No leakage:** `api_key` is a `SecretStr`; it is never logged, never
  returned, and never appears in error responses (verified by test).
- **Authorization preserved:** authentication runs inside
  `get_current_identity` as before; project/workspace scoping is unchanged
  (verified by test asserting 404 on cross-project job access with a valid
  key).

## Public endpoint decisions (intentional)

- `GET /api/v1/health` — public. Liveness/readiness probe for orchestrators;
  returns component status only (DB/Redis/queue reachability, depth counts),
  no sensitive data.
- `GET /api/v1/system/info` — public. Returns app name/version/environment —
  non-sensitive deployment metadata.
- `/docs`, `/openapi.json` — public in all environments (FastAPI default).
  Documented as acceptable for this deployment; if the API surface itself is
  sensitive, disable via `docs_url=None`/`openapi_url=None` in a future
  hardening pass (not changed here to avoid breaking the dashboard/dev flow).
- Everything else under `/api/v1/` requires `get_current_identity` and is
  therefore key-protected whenever a key is configured.

## Tests added (`tests/test_auth_hardening.py`, 13 tests)

- Config policy: production without key → rejected; production with key →
  accepted; development/test without key → accepted; empty-string key →
  rejected.
- Request auth (against `universal_growth_test`): dev without key → 200;
  missing key → 401; wrong key → 401; correct key via Bearer and X-API-Key →
  200; malformed `Authorization` scheme → 401; health/system-info public
  while ops overview returns 401; key value absent from error responses;
  project isolation (cross-project 404) still enforced with a valid key.

## Verification results

- `pytest tests/test_auth_hardening.py` — **13 passed**.
- `pytest tests/` (full backend suite incl. Phase 8 E2E `test_e2e_workers`,
  `test_e2e_f3`, `test_e2e_shutdown`) — **305 passed, 0 failed**
  (292 prior + 13 new).
- Manual `Settings()` checks confirmed production-without-key raises
  `ValidationError` before any app startup.
- No lint tooling is configured in the project (no ruff/flake8); no new
  dependencies installed.

## Remaining risks

- Single shared API key — no per-user identities, rotation, or rate limiting.
  Acceptable for current single-operator deployment; revisit for multi-user.
- OpenAPI/docs remain publicly reachable in production (see above).
- CORS origins remain the localhost defaults; production deployments must
  set `UGA_CORS_ORIGINS` explicitly — no wildcard was introduced.

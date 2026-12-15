# UGA Production Security Audit — Part 1

**Date:** 2026-12-13
**Scope:** Auth/session, authorization, project isolation, permission enforcement, secrets, CORS, injection, file access, SSRF.

---

## 1. Verdict summary

The codebase is **security-conscious by design**. Almost every surface inspected already has correct controls. **One confirmed defect found and fixed** (missing HTTP security headers). Remaining items are deployment limitations, not code defects.

## 2. Area-by-area findings

### Authentication & session — ✅ sound
- `get_current_identity` (`app/api/dependencies.py`): Bearer/`X-API-Key` auth via `hmac.compare_digest` (timing-safe).
- `Settings._require_api_key_outside_development`: refuses to boot in test/staging/production without `UGA_API_KEY` — misconfiguration cannot silently serve unauthenticated traffic.
- Existing `test_auth_hardening.py` (20 tests) covers all of this and passes.

### API authorization & project isolation — ✅ sound
- Every route file injects `get_current_identity`; every project-scoped route resolves via `get_project(id_or_slug, owner=identity.owner)` → cross-owner access is **404, never a leak** (verified live: `' OR 1=1--` slug → 404; `nonexistent` → 404).
- `system/info` exposes only name/version/environment (documented non-sensitive); `health`/`health/live` are probes; `ops/overview` is auth-protected (401 without key — tested).

### Permission enforcement — ✅ sound (verified in prior sessions)
- Campaign approval+budget gates, security scope/assessment-type gates, sales message verification gate, loop kill-switch + approval flow, learning validated-only gate, cross-product share-policy gate — all enforced at execution time.

### Secrets & credentials — ✅ sound
- All secrets are `SecretStr`; `.env` is **not** git-tracked (only `.env.example`).
- Integration credentials: write-only API, encrypted at rest via `CredentialCodec`, only `has_credential` boolean exposed — secrets never returned.
- API key never appears in error responses (tested).

### CORS — ✅ sound (verified live)
- `allow_origins` = localhost:5173/127.0.0.1:5173 only. Preflight from `https://evil.com` → **400, no allow-origin header**. Legit origin → `access-control-allow-origin: http://localhost:5173`.

### Input validation & injection — ✅ sound
- SQLAlchemy ORM throughout; only raw `text()` uses are static migration DDL — no string-interpolated queries.
- Pydantic validation on all inputs; error handler strips unsafe fields (`type`,`loc`,`msg` only).
- Live probes: path traversal `..%2F..%2Fetc%2Fpasswd` → 404; SQLi slug → 404.

### File access — ✅ no filesystem exposure found
- Policy documents, research vault, CRM data are all **DB-stored** — no user-controlled filesystem paths. No `UploadFile`/multipart handlers exist.

### SSRF — ✅ strong (`app/intelligence/fetcher.py`)
- Scheme allowlist, userinfo rejection, hostname denylist, port allowlist (80/443), DNS resolution + **public-IP-only** check, **IP pinning** (anti-DNS-rebinding), per-redirect re-validation.
- Security threat feeds use fixed vendor URLs. Authorized-target HTTP GETs in `security/discovery.py` are scope-gated by design.

## 3. Confirmed defect fixed

**Missing HTTP security headers** — no `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy` on any response (MIME-sniffing/clickjacking hardening gap).

**Fix:** added `SecurityHeadersMiddleware` in `app/main.py` (additive, `setdefault` so apps can override):
- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Referrer-Policy: no-referrer`
- `Permissions-Policy: camera=(), microphone=(), geolocation=()`

**Regression tests:** 2 new tests in `tests/test_auth_hardening.py` (`TestSecurityHeaders`) — headers on success and error responses.

## 4. Tests executed

| Suite | Result |
|---|---|
| `test_auth_hardening.py` | **22 passed** (incl. 2 new) |
| `test_security_research.py` + `test_stage141_security.py` | **50 passed** |
| Full backend suite | running at report time; prior run 1149/0-fail, no security-related changes expected to regress |

## 5. Live verification (API on :8000, latest code)

- `curl -I /api/v1/health` → `x-content-type-options: nosniff`, `x-frame-options: DENY`, `referrer-policy: no-referrer`, `permissions-policy: camera=(), microphone=(), geolocation=()` ✅
- CORS evil-origin preflight → 400 ✅; legit origin → allowed ✅
- SQLi/path-traversal/nonexistent project probes → clean 404s ✅
- `/docs` + `/openapi.json` → 200 (expected: `UGA_ENVIRONMENT=development`; auto-disabled in staging/production by `main.py`) ✅

## 6. Remaining security limitations (honest)

1. **No `UGA_API_KEY` configured** — running in `development` mode = unauthenticated single-tenant access. Required before any non-local deployment (config already enforces this outside dev).
2. **No rate limiting** on any endpoint — brute-force/DoS surface if exposed beyond localhost.
3. **No request body size limit** — large JSON payloads accepted.
4. **Single-owner model** — one API key = access to ALL projects; no per-user/per-project roles. By design for single-tenant, but not multi-tenant safe.
5. **`docs`/`openapi.json` exposed in development** — intentional; confirm `UGA_ENVIRONMENT` is set correctly in any deployed env.
6. TLS termination is assumed to be handled by a reverse proxy — uvicorn serves plain HTTP on localhost (acceptable for local dev).

**Scope completed.** No other production-readiness tasks started.

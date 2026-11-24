# Security Audit (defensive review)

## Verified controls
- Secrets: `SecretStr` everywhere; `.env` never committed (gitignored pattern); no credentials in logs/APIs; Fernet credential codec fails closed without `UGA_CREDENTIAL_ENCRYPTION_KEY`.
- AuthN/Z: optional `UGA_API_KEY` (Bearer/X-API-Key); when set, enforced on all `/api/v1` routes except health/system-info. Project scoping: every domain query filtered by `project_id`; cross-project → 404 (tested).
- Injection: ORM-only data access; no string-built SQL; `text()` used only for `SELECT 1` health check and fixed migration DDL.
- Deserialization: JSON only; no pickle/yaml.load/eval/exec/subprocess in `app/`.
- Audit integrity: append-only ledgers (RESTRICT FKs), project deletion blocked by audited children (explicit 409, not 500).
- Jobs: payload is JSON (no code execution); handler registry is code-side only; `PermanentJobError` for validation failures; `last_error` truncated, no stack traces in API.
- Integrations: approval-gated, payload-hash-bound, TTL expiry, rate-limited, sandbox-only adapter.

## Findings
| Sev | Finding | Evidence | Recommendation |
|---|---|---|---|
| Medium | API key optional — unset ⇒ all endpoints open | `dependencies.py` `get_current_identity` | Set `UGA_API_KEY` for any non-localhost deployment; document |
| Low | `/system/info`, `/health` unauthenticated | `routes/system.py`, `health.py` | Acceptable (non-sensitive); restrict at reverse proxy if desired |
| Low | CORS defaults localhost-only; configurable | `config.py:25` | Verify `UGA_CORS_ORIGINS` in production |
| Low | `last_error` stores exception messages — handler could embed sensitive text | `engine.py` `_finish` | Handler convention: never include secrets in exceptions |
| Info | Ops overview is global (all projects' job counts) behind API key | `services/ops.py` | Acceptable admin scope; revisit if multi-tenant SaaS |
| Info | No request rate limiting on API (only integration actions) | — | Optional: add middleware if exposed beyond localhost |

No Critical/High findings. No external systems tested (out of scope).

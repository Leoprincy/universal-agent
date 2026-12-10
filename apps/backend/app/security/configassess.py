"""Stage 14.4 — security configuration & exposure assessment.

Runs bounded, non-destructive checks against authorized inventory
assets: TLS/certificate configuration, HTTP security headers, cookie
flags, CORS policy, server disclosure, HTTPS redirect, DNSSEC, CAA,
SPF/DKIM/DMARC, exposed sensitive paths and administrative-interface
identification.

Every check is a single-purpose function producing an evidence-backed
outcome. A failed network request is recorded as ``unable_to_verify`` —
never as a vulnerability. No authentication bypass, brute force,
exploitation or destructive requests are performed; every outbound
call is a plain GET, a DNS-over-HTTPS lookup, or a TLS handshake to an
explicitly authorized target.

Authorization is enforced upstream: runs are created only through the
Stage 14.1 ``evaluate_assessment`` gate (assessment type
``security_config_assessment``) and revalidated at execution time.
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import re
import socket
import ssl
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Optional
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError, NotFoundError
from app.database.models import (
    SecurityAssessment,
    SecurityAuthorizationScope,
    SecurityConfigAssessmentRun,
    SecurityConfigFinding,
    SecurityInventoryAsset,
)
from app.security import discovery as disc
from app.security import service as sec

logger = logging.getLogger(__name__)

CONFIG_ASSESSMENT_TYPE = "security_config_assessment"
CONFIG_RUN_TYPE = "security.config.assess"

RESULTS = ("passed", "failed", "warning", "not_applicable",
           "unable_to_verify")
FINDING_STATUSES = ("open", "acknowledged", "resolved",
                    "false_positive")
SEVERITIES = ("critical", "high", "medium", "low", "info")

MAX_ASSETS_PER_RUN = 25
MAX_CHECKS_PER_RUN = 40
BODY_SAMPLE = 4096

WEB_ASSET_TYPES = {"domain", "subdomain", "hostname", "url", "ip",
                   "service", "website", "web_application"}
DNS_ASSET_TYPES = {"domain", "subdomain"}

USER_AGENT = "UGA-SecurityAssessment/14.4 (authorized-config-review)"
DOH_URL = "https://dns.google/resolve"

# well-known paths probed with single GETs — identification only
SENSITIVE_PATHS = (
    "/.git/HEAD", "/.env", "/server-status", "/actuator",
    "/phpinfo.php", "/.svn/entries",
)
ADMIN_PATHS = (
    "/admin", "/wp-admin/", "/phpmyadmin/", "/manager/html",
    "/adminer.php", "/console",
)
DKIM_SELECTORS = ("default", "google", "selector1", "selector2",
                  "k1", "mail", "s1", "s2")
SECURITY_HEADERS = (
    "strict-transport-security", "content-security-policy",
    "x-frame-options", "x-content-type-options", "referrer-policy",
    "permissions-policy",
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ── bounded network helpers (never raise) ─────────────────────────────────

_last_request = 0.0


def _throttle() -> None:
    """In-process pacing between outbound requests (per worker)."""
    global _last_request
    delay = get_settings().security_config_delay_seconds
    if delay <= 0:
        return
    elapsed = time.monotonic() - _last_request
    if elapsed < delay:
        time.sleep(delay - elapsed)
    _last_request = time.monotonic()


def _http_get(url: str, *, timeout: Optional[float] = None,
              allow_redirects: bool = False) -> dict[str, Any]:
    """Single bounded GET → {status, headers, body_sample, final_url,
    error}. Never raises; network failure → error string."""
    _throttle()
    t = timeout or get_settings().security_config_timeout_seconds
    try:
        with httpx.Client(
                timeout=t, follow_redirects=allow_redirects,
                headers={"User-Agent": USER_AGENT}) as client:
            r = client.get(url)
        headers = {k.lower(): v for k, v in r.headers.items()}
        # preserve every Set-Cookie value (httpx merges duplicates)
        sc = r.headers.get_list("set-cookie")
        if sc:
            headers["set-cookie"] = "\n".join(sc)
        return {
            "status": r.status_code,
            "headers": headers,
            "body_sample": r.content[:BODY_SAMPLE],
            "body_len": len(r.content),
            "final_url": str(r.url),
            "error": None,
        }
    except Exception as exc:  # noqa: BLE001 — recorded as evidence
        return {"status": None, "headers": {}, "body_sample": b"",
                "body_len": 0, "final_url": url,
                "error": f"{type(exc).__name__}: {exc}"[:300]}


def _dns_query(name: str, qtype: str) -> dict[str, Any]:
    """DNS-over-HTTPS lookup → {answers: [...], error}."""
    _throttle()
    t = get_settings().security_config_timeout_seconds
    try:
        with httpx.Client(timeout=t,
                          headers={"User-Agent": USER_AGENT}) as client:
            r = client.get(DOH_URL, params={"name": name,
                                            "type": qtype})
        data = r.json()
        return {"answers": data.get("Answer") or [],
                "status": r.status_code, "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"answers": [], "status": None,
                "error": f"{type(exc).__name__}: {exc}"[:300]}


def _tls_probe(host: str, port: int = 443) -> dict[str, Any]:
    """TLS handshake → cert details + negotiated version. Never raises.

    Tries a verifying handshake first; on certificate-validation
    failure retries unverified so protocol/cipher evidence is still
    captured and ``cert_verify_error`` records the validation problem
    (itself a finding, not a silent pass)."""
    _throttle()
    t = get_settings().security_config_timeout_seconds
    verify_err: Optional[str] = None
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=t) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as ssock:
                return {
                    "ok": True, "verified": True,
                    "tls_version": ssock.version(),
                    "cipher": ssock.cipher()[0] if ssock.cipher() else None,
                    "cert": ssock.getpeercert() or {},
                    "cert_verify_error": None,
                    "error": None,
                }
    except ssl.SSLCertVerificationError as exc:
        verify_err = f"{type(exc).__name__}: {exc}"[:300]
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "verified": False, "tls_version": None,
                "cipher": None, "cert": {}, "cert_verify_error": None,
                "error": f"{type(exc).__name__}: {exc}"[:300]}
    # validation failed — retry unverified for transport evidence
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with socket.create_connection((host, port), timeout=t) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as ssock:
                return {
                    "ok": True, "verified": False,
                    "tls_version": ssock.version(),
                    "cipher": ssock.cipher()[0] if ssock.cipher() else None,
                    "cert": {},
                    "cert_verify_error": verify_err,
                    "error": None,
                }
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "verified": False, "tls_version": None,
                "cipher": None, "cert": {},
                "cert_verify_error": verify_err,
                "error": f"{type(exc).__name__}: {exc}"[:300]}


def _tls_version_accepted(host: str, port: int,
                          version: ssl.TLSVersion) -> Optional[bool]:
    """True/False when a handshake with the given max TLS version
    succeeds/fails; None when the local SSL stack cannot express it."""
    _throttle()
    t = get_settings().security_config_timeout_seconds
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.maximum_version = version
        with socket.create_connection((host, port), timeout=t) as sock:
            with ctx.wrap_socket(sock, server_hostname=host):
                return True
    except ssl.SSLError as exc:
        msg = str(exc).lower()
        if "no protocols" in msg or "unsupported" in msg:
            return None
        return False
    except Exception:  # noqa: BLE001 — timeout/refused → not accepted
        return False


# ── asset / target helpers ────────────────────────────────────────────────


def _asset_host(asset: SecurityInventoryAsset) -> Optional[str]:
    """Extract a connectable host from an asset identifier."""
    ident = (asset.identifier or "").strip()
    if not ident:
        return None
    if "://" in ident:
        host = urlparse(ident).hostname
        return host.lower() if host else None
    host = ident.split("/")[0].split(":")[0].lower().rstrip(".")
    return host or None


def _registrable_name(host: str) -> str:
    """Best-effort registrable-ish name for DNS checks: use the host
    itself (DMARC/SPF apply per-name; org-domain policies cover
    subdomains)."""
    return host.lower().rstrip(".")


def _asset_in_scope(session: Session, project_id: str,
                    scope: SecurityAuthorizationScope,
                    asset: SecurityInventoryAsset) -> bool:
    if asset.scope_id == scope.id:
        return True
    return disc.identifier_in_scope(session, project_id, scope,
                                    asset.identifier)


# ── check outcome + registry ──────────────────────────────────────────────


@dataclass
class Outcome:
    result: str
    severity: str = "info"
    confidence: str = "high"
    detail: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)
    remediation: Optional[str] = None
    method: str = "passive"

    def finding_kwargs(self, check: "CheckDef") -> dict[str, Any]:
        return {
            "result": self.result,
            "severity": self.severity,
            "confidence": self.confidence,
            "detail": self.detail or None,
            "evidence_json": self.evidence or None,
            "remediation": self.remediation or check.remediation,
            "method": self.method,
            "check_title": check.title,
        }


@dataclass
class CheckDef:
    id: str
    title: str
    description: str
    asset_types: frozenset
    method: str                 # https_get | dns | tls | composite
    severity: str               # severity when the check fails
    remediation: Optional[str]
    run: Callable[["CheckCtx"], Outcome]

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id, "title": self.title,
            "description": self.description,
            "asset_types": sorted(self.asset_types),
            "method": self.method, "severity": self.severity,
            "remediation": self.remediation,
        }


@dataclass
class CheckCtx:
    session: Session
    asset: SecurityInventoryAsset
    host: Optional[str]
    name: Optional[str]          # DNS name for email/dns checks
    timeout: float
    cache: dict = field(default_factory=dict)  # per-run GET cache


# ── individual checks ─────────────────────────────────────────────────────


def _check_tls_certificate(ctx: CheckCtx) -> Outcome:
    host = ctx.host
    if not host:
        return Outcome("not_applicable", detail="no connectable host")
    p = _tls_probe(host)
    if not p["ok"]:
        return Outcome("unable_to_verify", confidence="high",
                       detail=f"TLS handshake failed: {p['error']}",
                       evidence={"host": host, "port": 443,
                                 "error": p["error"]},
                       method="tls_handshake")
    if not p.get("verified", True):
        # transport works but the certificate failed validation —
        # that is itself a configuration finding.
        return Outcome(
            "failed", severity="medium", confidence="high",
            detail="TLS certificate validation failed: "
                   f"{p.get('cert_verify_error')}",
            evidence={"host": host, "port": 443,
                      "tls_version": p["tls_version"],
                      "cipher": p["cipher"],
                      "cert_verify_error": p.get("cert_verify_error")},
            method="tls_handshake",
            remediation="Fix the certificate chain/hostname so TLS "
                        "validation succeeds for clients.")
    cert = p["cert"]
    nb = cert.get("notBefore")
    na = cert.get("notAfter")

    def _dn(dn: Any) -> dict[str, str]:
        out: dict[str, str] = {}
        for rdn in dn or ():
            pairs = rdn if isinstance(rdn, (tuple, list)) else ()
            for item in pairs:
                if isinstance(item, (tuple, list)) and len(item) == 2:
                    out[str(item[0])] = str(item[1])
        return out

    ev = {"host": host, "tls_version": p["tls_version"],
          "cipher": p["cipher"],
          "issuer": _dn(cert.get("issuer")),
          "subject": _dn(cert.get("subject")),
          "not_before": nb, "not_after": na}
    try:
        import ssl as _ssl
        expiry = _ssl.cert_time_to_seconds(na)
        days_left = (expiry - time.time()) / 86400.0
        ev["days_until_expiry"] = round(days_left, 1)
    except Exception:  # noqa: BLE001
        days_left = None
    if days_left is not None and days_left < 0:
        return Outcome("failed", severity="high", detail=
                       f"certificate expired {-days_left:.0f} days ago",
                       evidence=ev, method="tls_handshake")
    if days_left is not None and days_left < 30:
        return Outcome("warning", severity="medium",
                       detail=f"certificate expires in {days_left:.0f} days",
                       evidence=ev, method="tls_handshake")
    if days_left is None:
        return Outcome("unable_to_verify",
                       detail="certificate expiry unparsable",
                       evidence=ev, method="tls_handshake")
    return Outcome("passed", detail="certificate valid",
                   evidence=ev, method="tls_handshake")


def _check_tls_legacy(ctx: CheckCtx) -> Outcome:
    host = ctx.host
    if not host:
        return Outcome("not_applicable", detail="no connectable host")
    accepted = {}
    undecidable = False
    for label, ver in (("TLSv1.0", ssl.TLSVersion.TLSv1),
                       ("TLSv1.1", ssl.TLSVersion.TLSv1_1)):
        r = _tls_version_accepted(host, 443, ver)
        if r is None:
            undecidable = True
        else:
            accepted[label] = r
    ev = {"host": host, "accepted": accepted}
    bad = [k for k, v in accepted.items() if v]
    if bad:
        return Outcome("failed", severity="high",
                       detail=f"legacy protocol accepted: {', '.join(bad)}",
                       evidence=ev, method="tls_handshake")
    if not accepted and undecidable:
        return Outcome("unable_to_verify",
                       detail="local SSL stack cannot test legacy "
                              "protocols", evidence=ev,
                       method="tls_handshake")
    return Outcome("passed",
                   detail="TLS 1.0/1.1 not accepted",
                   evidence=ev, method="tls_handshake")


def _check_https_redirect(ctx: CheckCtx) -> Outcome:
    host = ctx.host
    if not host:
        return Outcome("not_applicable", detail="no connectable host")
    r = _http_get(f"http://{host}/", allow_redirects=False)
    ev = {"url": f"http://{host}/", "status": r["status"],
          "location": r["headers"].get("location"),
          "error": r["error"]}
    if r["error"]:
        return Outcome("unable_to_verify", detail=r["error"],
                       evidence=ev, method="http_get")
    if r["status"] in (301, 302, 303, 307, 308):
        loc = (r["headers"].get("location") or "")
        if loc.startswith("https://") or "//" in loc[:2]:
            return Outcome("passed",
                           detail="HTTP redirects to HTTPS",
                           evidence=ev, method="http_get")
        return Outcome("warning", severity="low",
                       detail=f"redirect to non-HTTPS: {loc[:80]}",
                       evidence=ev, method="http_get")
    if r["status"] and 200 <= r["status"] < 400:
        return Outcome("failed", severity="medium",
                       detail="plain HTTP serves content without "
                              "redirecting to HTTPS",
                       evidence=ev, method="http_get")
    return Outcome("unable_to_verify",
                   detail=f"unexpected status {r['status']}",
                   evidence=ev, method="http_get")


def _fetch_https_root(ctx: CheckCtx) -> dict[str, Any]:
    """GET https://host/ once per run (cached on ctx); fall back to
    http only when https is unreachable (recorded in evidence)."""
    host = ctx.host
    key = ("root", host)
    if key in ctx.cache:
        return ctx.cache[key]
    r = _http_get(f"https://{host}/", allow_redirects=True)
    via = "https"
    if r["error"]:
        r2 = _http_get(f"http://{host}/", allow_redirects=True)
        if not r2["error"]:
            r, via = r2, "http"
    out = {"resp": r, "via": via}
    ctx.cache[key] = out
    return out


def _check_security_headers(ctx: CheckCtx) -> Outcome:
    host = ctx.host
    if not host:
        return Outcome("not_applicable", detail="no connectable host")
    got = _fetch_https_root(ctx)
    r, via = got["resp"], got["via"]
    ev = {"url": f"{via}://{host}/", "status": r["status"],
          "via": via, "error": r["error"]}
    if r["error"]:
        return Outcome("unable_to_verify", detail=r["error"],
                       evidence=ev, method="http_get")
    present = {h: r["headers"].get(h) for h in SECURITY_HEADERS
               if r["headers"].get(h)}
    missing = [h for h in SECURITY_HEADERS if h not in present]
    ev["present"] = present
    ev["missing"] = missing
    if not missing:
        return Outcome("passed", detail="all baseline headers present",
                       evidence=ev, method="http_get")
    sev = "medium" if any(h in missing for h in (
        "strict-transport-security", "content-security-policy",
        "x-content-type-options")) else "low"
    return Outcome("warning", severity=sev,
                   detail=f"missing headers: {', '.join(missing)}",
                   evidence=ev, method="http_get")


def _check_cookie_flags(ctx: CheckCtx) -> Outcome:
    host = ctx.host
    if not host:
        return Outcome("not_applicable", detail="no connectable host")
    got = _fetch_https_root(ctx)
    r = got["resp"]
    cookies = r["headers"].get("set-cookie")
    # httpx joins multiple Set-Cookie headers; split conservatively
    ev = {"url": f"{got['via']}://{host}/", "status": r["status"],
          "error": r["error"]}
    if r["error"]:
        return Outcome("unable_to_verify", detail=r["error"],
                       evidence=ev, method="http_get")
    if not cookies:
        return Outcome("not_applicable",
                       detail="no Set-Cookie header observed",
                       evidence=ev, method="http_get")
    # multiple Set-Cookie values are newline-joined by _http_get;
    # split on cookie boundaries — a comma inside Expires=... is not a
    # boundary (the next token starts with a letter, dates with a digit).
    raw = cookies[:4000]
    cookie_blobs = [b.strip() for b in re.split(
        r"[\n,]\s*(?=[A-Za-z_][\w.\-]*=)", raw) if b.strip()]
    flags = {"secure": 0, "httponly": 0, "samesite": 0,
             "total": len(cookie_blobs)}
    weak = []
    for blob in cookie_blobs:
        low = blob.lower()
        name = blob.split("=", 1)[0].strip()[:40]
        if "secure" in low:
            flags["secure"] += 1
        else:
            weak.append(f"{name} (no Secure)")
        if "httponly" in low:
            flags["httponly"] += 1
        else:
            weak.append(f"{name} (no HttpOnly)")
        if "samesite" in low:
            flags["samesite"] += 1
        else:
            weak.append(f"{name} (no SameSite)")
    ev["flags"] = flags
    ev["weak_cookies"] = sorted(set(weak))[:10]
    ev["set_cookie_sample"] = raw[:500]
    if flags["secure"] == flags["total"] and \
            flags["httponly"] == flags["total"] and \
            flags["samesite"] == flags["total"]:
        return Outcome("passed", detail="all cookies flagged",
                       evidence=ev, method="http_get")
    return Outcome("warning", severity="medium",
                   detail="cookies missing Secure/HttpOnly/SameSite",
                   evidence=ev, method="http_get")


def _check_cors_policy(ctx: CheckCtx) -> Outcome:
    host = ctx.host
    if not host:
        return Outcome("not_applicable", detail="no connectable host")
    got = _fetch_https_root(ctx)
    r = got["resp"]
    acao = r["headers"].get("access-control-allow-origin")
    acac = r["headers"].get("access-control-allow-credentials")
    ev = {"url": f"{got['via']}://{host}/", "status": r["status"],
          "acao": acao, "acac": acac, "error": r["error"]}
    if r["error"]:
        return Outcome("unable_to_verify", detail=r["error"],
                       evidence=ev, method="http_get")
    if not acao:
        return Outcome("not_applicable",
                       detail="no CORS headers observed",
                       evidence=ev, method="http_get")
    if acao.strip() == "*" and (acac or "").lower() == "true":
        return Outcome("failed", severity="medium",
                       detail="CORS allows any origin with credentials",
                       evidence=ev, method="http_get")
    if acao.strip() == "*":
        return Outcome("warning", severity="low",
                       detail="CORS wildcard origin (no credentials)",
                       evidence=ev, method="http_get")
    return Outcome("passed", detail="CORS origin is restricted",
                   evidence=ev, method="http_get")


def _check_server_disclosure(ctx: CheckCtx) -> Outcome:
    host = ctx.host
    if not host:
        return Outcome("not_applicable", detail="no connectable host")
    got = _fetch_https_root(ctx)
    r = got["resp"]
    h = r["headers"]
    disc_headers = {k: h[k] for k in
                    ("server", "x-powered-by", "x-aspnet-version",
                     "x-generator") if h.get(k)}
    ev = {"url": f"{got['via']}://{host}/", "status": r["status"],
          "headers": disc_headers, "error": r["error"]}
    if r["error"]:
        return Outcome("unable_to_verify", detail=r["error"],
                       evidence=ev, method="http_get")
    if not disc_headers:
        return Outcome("passed",
                       detail="no software-disclosing headers",
                       evidence=ev, method="http_get")
    return Outcome("warning", severity="low",
                   detail="server/software version disclosed in headers",
                   evidence=ev, method="http_get")


def _check_dnssec(ctx: CheckCtx) -> Outcome:
    name = ctx.name
    if not name:
        return Outcome("not_applicable", detail="not a DNS name asset")
    r = _dns_query(name, "DS")
    ev = {"name": name, "type": "DS",
          "answers": len(r["answers"]), "error": r["error"]}
    if r["error"]:
        return Outcome("unable_to_verify", detail=r["error"],
                       evidence=ev, method="dns_doh")
    if r["answers"]:
        return Outcome("passed", detail="DS record present (signed)",
                       evidence=ev, method="dns_doh")
    return Outcome("warning", severity="low",
                   detail="no DS record — zone may be unsigned",
                   evidence=ev, method="dns_doh",
                   remediation="Consider enabling DNSSEC for the zone.")


def _check_caa(ctx: CheckCtx) -> Outcome:
    name = ctx.name
    if not name:
        return Outcome("not_applicable", detail="not a DNS name asset")
    r = _dns_query(name, "257")  # CAA
    ev = {"name": name, "type": "CAA",
          "answers": len(r["answers"]), "error": r["error"]}
    if r["error"]:
        return Outcome("unable_to_verify", detail=r["error"],
                       evidence=ev, method="dns_doh")
    if r["answers"]:
        return Outcome("passed", detail="CAA record present",
                       evidence=ev, method="dns_doh")
    return Outcome("warning", severity="low",
                   detail="no CAA record — any CA may issue",
                   evidence=ev, method="dns_doh",
                   remediation="Publish CAA records restricting "
                               "certificate issuance.")


def _txt_has(name: str, needle: str) -> tuple[Optional[bool], dict]:
    """TXT lookup → (found, evidence). None on query failure."""
    r = _dns_query(name, "TXT")
    ev = {"name": name, "answers": len(r["answers"]),
          "error": r["error"]}
    if r["error"]:
        return None, ev
    for a in r["answers"]:
        data = str(a.get("data") or "")
        if needle.lower() in data.lower():
            ev["matched"] = data[:160]
            return True, ev
    return False, ev


def _check_spf(ctx: CheckCtx) -> Outcome:
    name = ctx.name
    if not name:
        return Outcome("not_applicable", detail="not a DNS name asset")
    found, ev = _txt_has(name, "v=spf1")
    if found is None:
        return Outcome("unable_to_verify", detail=ev["error"],
                       evidence=ev, method="dns_doh")
    if found:
        return Outcome("passed", detail="SPF record present",
                       evidence=ev, method="dns_doh")
    return Outcome("warning", severity="medium",
                   detail="no SPF record — domain may be spoofable",
                   evidence=ev, method="dns_doh",
                   remediation="Publish an SPF TXT record.")


def _check_dmarc(ctx: CheckCtx) -> Outcome:
    name = ctx.name
    if not name:
        return Outcome("not_applicable", detail="not a DNS name asset")
    dmarc_name = f"_dmarc.{name}"
    found, ev = _txt_has(dmarc_name, "v=DMARC1")
    ev["queried_name"] = dmarc_name
    if found is None:
        return Outcome("unable_to_verify", detail=ev["error"],
                       evidence=ev, method="dns_doh")
    if found:
        return Outcome("passed", detail="DMARC record present",
                       evidence=ev, method="dns_doh")
    return Outcome("warning", severity="medium",
                   detail="no DMARC record",
                   evidence=ev, method="dns_doh",
                   remediation="Publish a _dmarc TXT record "
                               "(start p=none).")


def _check_dkim(ctx: CheckCtx) -> Outcome:
    name = ctx.name
    if not name:
        return Outcome("not_applicable", detail="not a DNS name asset")
    tried = []
    for sel in DKIM_SELECTORS:
        qname = f"{sel}._domainkey.{name}"
        found, ev = _txt_has(qname, "v=DKIM1")
        tried.append({"selector": sel, "found": found})
        if found:
            return Outcome("passed",
                           detail=f"DKIM key found (selector {sel})",
                           evidence={"name": name, "tried": tried,
                                     "matched": ev.get("matched")},
                           method="dns_doh")
    return Outcome("warning", severity="low",
                   detail="no DKIM key found for common selectors",
                   evidence={"name": name, "tried": tried},
                   method="dns_doh",
                   remediation="Publish DKIM keys for your mail "
                               "selectors.")


def _check_sensitive_paths(ctx: CheckCtx) -> Outcome:
    host = ctx.host
    if not host:
        return Outcome("not_applicable", detail="no connectable host")
    scheme = "https"
    base = f"{scheme}://{host}"
    # confirm https reachable first
    probe = _http_get(f"{base}/", allow_redirects=False)
    if probe["error"]:
        scheme = "http"
        base = f"http://{host}"
        probe = _http_get(f"{base}/", allow_redirects=False)
        if probe["error"]:
            return Outcome("unable_to_verify",
                           detail=probe["error"],
                           evidence={"host": host,
                                     "error": probe["error"]},
                           method="http_get")
    hits = []
    checked = 0
    errors = 0
    for path in SENSITIVE_PATHS:
        r = _http_get(f"{base}{path}", allow_redirects=False)
        checked += 1
        if r["error"]:
            errors += 1
            continue
        st = r["status"] or 0
        ct = (r["headers"].get("content-type") or "").lower()
        body = r["body_sample"][:120]
        suspicious = False
        indicator = None
        if st == 200:
            if path == "/.git/HEAD" and body.lstrip().startswith(b"ref:"):
                suspicious, indicator = True, "git HEAD content"
            elif path == "/.env" and (b"=" in body or
                                      b"PATH" in body.upper()):
                suspicious, indicator = True, "env-like content"
            elif path.endswith((".php", ".phpinfo")) and \
                    b"php version" in body.lower():
                suspicious, indicator = True, "phpinfo output"
            elif st == 200 and "text" in ct and r["body_len"] < 5000 \
                    and path in ("/server-status", "/actuator",
                                 "/.svn/entries"):
                suspicious, indicator = True, "small text response"
        if suspicious:
            hits.append({"path": path, "status": st,
                         "content_type": ct,
                         "indicator": indicator,
                         "body_sha256": hashlib.sha256(
                             r["body_sample"]).hexdigest()[:16]})
    ev = {"host": host, "scheme": scheme, "paths_checked": checked,
          "errors": errors, "hits": hits}
    if hits:
        return Outcome("failed", severity="high",
                       detail="sensitive path(s) publicly reachable: "
                              + ", ".join(h["path"] for h in hits),
                       evidence=ev, method="http_get",
                       remediation="Restrict access to these paths "
                                   "at the web server / WAF.")
    if errors == checked:
        return Outcome("unable_to_verify",
                       detail="all path probes failed",
                       evidence=ev, method="http_get")
    return Outcome("passed",
                   detail="no sensitive paths exposed",
                   evidence=ev, method="http_get")


def _check_admin_interface(ctx: CheckCtx) -> Outcome:
    host = ctx.host
    if not host:
        return Outcome("not_applicable", detail="no connectable host")
    scheme = "https"
    base = f"{scheme}://{host}"
    probe = _http_get(f"{base}/", allow_redirects=False)
    if probe["error"]:
        scheme = "http"
        base = f"http://{host}"
        probe = _http_get(f"{base}/", allow_redirects=False)
        if probe["error"]:
            return Outcome("unable_to_verify",
                           detail=probe["error"],
                           evidence={"host": host,
                                     "error": probe["error"]},
                           method="http_get")
    found = []
    protected = []
    errors = 0
    login_markers = (b"password", b"login", b"sign in", b"log in",
                     b"username", b"wp-login", b"admin")
    for path in ADMIN_PATHS:
        r = _http_get(f"{base}{path}", allow_redirects=False)
        if r["error"]:
            errors += 1
            continue
        st = r["status"] or 0
        body = r["body_sample"].lower()
        if st in (401, 403):
            protected.append({"path": path, "status": st})
        elif 200 <= st < 300 and any(m in body for m in login_markers):
            found.append({"path": path, "status": st,
                          "content_type": r["headers"].get(
                              "content-type", "")})
        elif 300 <= st < 400:
            loc = r["headers"].get("location", "")
            protected.append({"path": path, "status": st,
                              "redirect": loc[:80]})
    ev = {"host": host, "scheme": scheme, "found": found,
          "protected": protected, "errors": errors}
    if found:
        return Outcome("warning", severity="medium",
                       confidence="medium",
                       detail="possible administrative interface "
                              "reachable: "
                              + ", ".join(f["path"] for f in found),
                       evidence=ev, method="http_get",
                       remediation="Verify administrative interfaces "
                                   "require strong authentication and "
                                   "are restricted by network policy.")
    if errors == len(ADMIN_PATHS):
        return Outcome("unable_to_verify",
                       detail="all probes failed", evidence=ev,
                       method="http_get")
    return Outcome("passed",
                   detail="no unauthenticated admin interface detected",
                   evidence=ev, method="http_get")


CHECKS: dict[str, CheckDef] = {}


def _reg(c: CheckDef) -> CheckDef:
    CHECKS[c.id] = c
    return c


_reg(CheckDef(
    id="tls.certificate", title="TLS certificate validity",
    description="Handshake and evaluate certificate expiry, issuer "
                "and negotiated TLS version.",
    asset_types=frozenset(WEB_ASSET_TYPES), method="tls_handshake",
    severity="high",
    remediation="Renew the certificate before expiry; investigate "
                "issuer changes.",
    run=_check_tls_certificate))

_reg(CheckDef(
    id="tls.legacy_protocol", title="Legacy TLS protocol acceptance",
    description="Probe whether TLS 1.0/1.1 handshakes are accepted.",
    asset_types=frozenset(WEB_ASSET_TYPES), method="tls_handshake",
    severity="high",
    remediation="Disable TLS 1.0/1.1; require TLS 1.2+.",
    run=_check_tls_legacy))

_reg(CheckDef(
    id="http.https_redirect", title="HTTPS redirect",
    description="Plain HTTP must redirect to HTTPS.",
    asset_types=frozenset(WEB_ASSET_TYPES), method="http_get",
    severity="medium",
    remediation="Redirect all HTTP traffic to HTTPS.",
    run=_check_https_redirect))

_reg(CheckDef(
    id="http.security_headers", title="HTTP security headers",
    description="Baseline headers: HSTS, CSP, X-Frame-Options, "
                "X-Content-Type-Options, Referrer-Policy, "
                "Permissions-Policy.",
    asset_types=frozenset(WEB_ASSET_TYPES), method="http_get",
    severity="medium",
    remediation="Configure baseline security headers at the web "
                "server or application.",
    run=_check_security_headers))

_reg(CheckDef(
    id="http.cookie_flags", title="Cookie security flags",
    description="Set-Cookie must carry Secure, HttpOnly and SameSite.",
    asset_types=frozenset(WEB_ASSET_TYPES), method="http_get",
    severity="medium",
    remediation="Set Secure, HttpOnly and SameSite on session "
                "cookies.",
    run=_check_cookie_flags))

_reg(CheckDef(
    id="web.cors_policy", title="CORS policy",
    description="Wildcard origin combined with credentials is unsafe.",
    asset_types=frozenset(WEB_ASSET_TYPES), method="http_get",
    severity="medium",
    remediation="Restrict Access-Control-Allow-Origin to trusted "
                "origins.",
    run=_check_cors_policy))

_reg(CheckDef(
    id="http.server_disclosure", title="Server/software disclosure",
    description="Server / X-Powered-By headers reveal versions.",
    asset_types=frozenset(WEB_ASSET_TYPES), method="http_get",
    severity="low",
    remediation="Suppress or genericize version-disclosing headers.",
    run=_check_server_disclosure))

_reg(CheckDef(
    id="dns.dnssec", title="DNSSEC",
    description="Zone should publish DS records (signed delegation).",
    asset_types=frozenset(DNS_ASSET_TYPES), method="dns_doh",
    severity="low",
    remediation="Enable DNSSEC signing for the zone.",
    run=_check_dnssec))

_reg(CheckDef(
    id="dns.caa", title="CAA records",
    description="CAA records restrict which CAs may issue certs.",
    asset_types=frozenset(DNS_ASSET_TYPES), method="dns_doh",
    severity="low",
    remediation="Publish CAA records for your domains.",
    run=_check_caa))

_reg(CheckDef(
    id="email.spf", title="SPF record",
    description="SPF TXT record reduces email spoofing.",
    asset_types=frozenset(DNS_ASSET_TYPES), method="dns_doh",
    severity="medium",
    remediation="Publish an SPF TXT record for the domain.",
    run=_check_spf))

_reg(CheckDef(
    id="email.dmarc", title="DMARC record",
    description="_dmarc TXT record enables spoofing reports/policy.",
    asset_types=frozenset(DNS_ASSET_TYPES), method="dns_doh",
    severity="medium",
    remediation="Publish a DMARC record (start with p=none).",
    run=_check_dmarc))

_reg(CheckDef(
    id="email.dkim", title="DKIM key",
    description="DKIM public key published for common selectors.",
    asset_types=frozenset(DNS_ASSET_TYPES), method="dns_doh",
    severity="low",
    remediation="Publish DKIM keys for your mail selectors.",
    run=_check_dkim))

_reg(CheckDef(
    id="exposure.sensitive_paths", title="Sensitive path exposure",
    description="Well-known sensitive files must not be publicly "
                "reachable (identification only — no content theft).",
    asset_types=frozenset(WEB_ASSET_TYPES), method="http_get",
    severity="high",
    remediation="Block or authenticate access to sensitive paths.",
    run=_check_sensitive_paths))

_reg(CheckDef(
    id="exposure.admin_interface", title="Admin interface exposure",
    description="Safe identification of reachable administrative "
                "interfaces (single GETs, no auth attempts).",
    asset_types=frozenset(WEB_ASSET_TYPES), method="http_get",
    severity="medium",
    remediation="Restrict admin interfaces by network policy and "
                "strong authentication.",
    run=_check_admin_interface))


def list_checks() -> list[dict[str, Any]]:
    return [c.public() for c in CHECKS.values()]


# ── orchestration ─────────────────────────────────────────────────────────


def request_config_assessment(
    session: Session, project_id: str, *,
    scope_id: str,
    asset_ids: Optional[list[str]] = None,
    check_ids: Optional[list[str]] = None,
    actor: str = "default",
) -> SecurityConfigAssessmentRun:
    """Create an authorized configuration/exposure assessment.

    Gate: one ``security_config_assessment`` SecurityAssessment through
    the Stage 14.1 engine; targets are the identifiers of the selected
    in-scope assets.
    """
    scope = session.get(SecurityAuthorizationScope, scope_id)
    if scope is None or scope.project_id != project_id:
        raise NotFoundError("Authorization scope not found")

    if check_ids:
        unknown = [c for c in check_ids if c not in CHECKS]
        if unknown:
            raise ConflictError(
                f"Unknown check ids: {', '.join(unknown)}",
                code="unknown_checks")

    q = select(SecurityInventoryAsset).where(
        SecurityInventoryAsset.project_id == project_id)
    if asset_ids:
        q = q.where(SecurityInventoryAsset.id.in_(asset_ids))
    candidates = session.scalars(q).all()
    if not candidates:
        raise ConflictError("No inventory assets to assess",
                            code="empty_assets")
    if len(candidates) > MAX_ASSETS_PER_RUN:
        raise ConflictError(
            f"At most {MAX_ASSETS_PER_RUN} assets per assessment",
            code="too_many_assets")

    assets = [a for a in candidates
              if _asset_in_scope(session, project_id, scope, a)]
    if not assets:
        raise ConflictError(
            "No assets tied to this scope to assess",
            code="no_in_scope_assets")

    targets = sorted({a.identifier for a in assets})
    assessment, decision = sec.request_assessment(
        session, project_id, scope_id=scope_id,
        assessment_type=CONFIG_ASSESSMENT_TYPE, targets=targets,
        actor=actor,
        notes=f"config assessment {len(assets)} assets, "
              f"{len(check_ids or list_checks_ids())} checks")

    run = SecurityConfigAssessmentRun(
        id=str(uuid.uuid4()), project_id=project_id, scope_id=scope_id,
        assessment_ids_json={"assessment_id": assessment.id},
        asset_ids_json=[a.id for a in assets],
        check_ids_json=list(check_ids) if check_ids else None,
        status="authorized" if decision["allowed"] else "blocked",
        requested_by=actor)
    if run.status == "blocked":
        run.error = (f"config assessment not permitted: "
                     f"{decision['reason']}")
        run.finished_at = _now()
        assessment.status = "blocked"
        assessment.finished_at = _now()
    session.add(run)
    sec.record_audit(
        session, project_id, "config_assessment_requested", actor,
        scope_id=scope_id,
        details={"run_id": run.id, "assets": len(assets),
                 "checks": run.check_ids_json,
                 "status": run.status})
    session.flush()
    return run


def list_checks_ids() -> list[str]:
    return sorted(CHECKS.keys())


def cancel_config_assessment(session: Session,
                             run: SecurityConfigAssessmentRun,
                             actor: str) -> SecurityConfigAssessmentRun:
    if run.status in ("completed", "partial", "failed", "blocked",
                      "cancelled"):
        raise ConflictError(
            f"Cannot cancel assessment in status '{run.status}'",
            code="invalid_run_transition")
    run.cancel_requested_at = _now()
    run.cancel_requested_by = actor
    if run.status == "requested":
        run.status = "cancelled"
        run.finished_at = _now()
    session.flush()
    return run


def _cancelled(session: Session, run: SecurityConfigAssessmentRun
               ) -> bool:
    # Targeted column read — session.expire(run) would discard the
    # pending stats_json write made just before the final check.
    return session.scalar(
        select(SecurityConfigAssessmentRun.cancel_requested_at)
        .where(SecurityConfigAssessmentRun.id == run.id)) is not None


def _finish_assessment(session: Session,
                       run: SecurityConfigAssessmentRun,
                       status: str) -> None:
    aid = (run.assessment_ids_json or {}).get("assessment_id")
    if not aid:
        return
    a = session.get(SecurityAssessment, aid)
    if a is not None and a.status in ("requested", "authorized",
                                      "running"):
        a.status = status
        a.finished_at = _now()


def _upsert_finding(
    session: Session, run: SecurityConfigAssessmentRun,
    asset: SecurityInventoryAsset, check: CheckDef,
    outcome: Outcome,
) -> SecurityConfigFinding:
    """Dedup on (project, asset, check): refresh mutable fields,
    never resurrect a triaged status."""
    f = session.scalar(
        select(SecurityConfigFinding).where(
            SecurityConfigFinding.project_id == run.project_id,
            SecurityConfigFinding.asset_id == asset.id,
            SecurityConfigFinding.check_id == check.id))
    now = _now()
    kw = outcome.finding_kwargs(check)
    if f is None:
        f = SecurityConfigFinding(
            id=str(uuid.uuid4()), project_id=run.project_id,
            asset_id=asset.id, check_id=check.id)
        session.add(f)
    f.run_id = run.id
    for k, v in kw.items():
        setattr(f, k, v)
    f.checked_at = now
    session.flush()
    return f


def _applicable_checks(asset: SecurityInventoryAsset,
                       selected: Optional[list[str]]) -> list[CheckDef]:
    atype = (asset.asset_type or "").lower()
    ids = selected if selected else sorted(CHECKS.keys())
    return [CHECKS[i] for i in ids
            if i in CHECKS
            and (atype in CHECKS[i].asset_types
                 or not CHECKS[i].asset_types)]


def execute_config_assessment(session: Session, run_id: str,
                              job_id: Optional[str] = None
                              ) -> dict[str, Any]:
    """Execute an authorized configuration & exposure assessment.

    All network access is bounded (per-check timeouts, pacing delay,
    cancellation between checks). Check failures are evidence, not
    crashes; unexpected check errors degrade the run to ``partial``.
    """
    run = session.get(SecurityConfigAssessmentRun, run_id)
    if run is None:
        raise NotFoundError("Config assessment run not found")
    if run.status in ("completed", "partial", "failed", "blocked",
                      "cancelled"):
        return {"status": run.status, "reason": "already terminal"}

    dis = sec.security_disabled(session, run.project_id)
    if dis is not None:
        run.status = "blocked"
        run.error = f"security_disabled:{dis}"
        run.finished_at = _now()
        _finish_assessment(session, run, "blocked")
        sec.record_audit(
            session, run.project_id, "config_assessment_blocked",
            "system", scope_id=run.scope_id,
            details={"run_id": run.id, "reason": run.error})
        session.flush()
        return {"status": "blocked", "reason": run.error}

    scope = session.get(SecurityAuthorizationScope, run.scope_id)
    if scope is None or scope.project_id != run.project_id:
        run.status = "failed"
        run.error = "scope missing"
        run.finished_at = _now()
        _finish_assessment(session, run, "failed")
        session.flush()
        return {"status": "failed", "reason": "scope missing"}

    eff = sec.effective_scope_status(scope)
    if eff != "active":
        run.status = "blocked"
        run.error = f"scope not active: {eff}"
        run.finished_at = _now()
        _finish_assessment(session, run, "blocked")
        session.flush()
        return {"status": "blocked", "reason": run.error}

    run.status = "running"
    run.started_at = _now()
    if job_id:
        run.job_id = job_id
    _finish_assessment(session, run, "running")
    session.flush()

    stats: dict[str, Any] = {
        "assets_total": 0, "assets_assessed": 0,
        "checks_total": 0, "checks_completed": 0,
        "check_errors": 0, "by_result": {},
        "current": None,
    }
    run.stats_json = stats
    session.flush()

    asset_ids = run.asset_ids_json or []
    assets = session.scalars(
        select(SecurityInventoryAsset).where(
            SecurityInventoryAsset.id.in_(asset_ids))).all()
    stats["assets_total"] = len(assets)
    selected = run.check_ids_json
    timeout = get_settings().security_config_timeout_seconds

    unexpected = 0
    for asset in assets:
        if _cancelled(session, run):
            break
        if not _asset_in_scope(session, run.project_id, scope, asset):
            continue
        stats["assets_assessed"] += 1
        host = _asset_host(asset)
        is_ip = False
        try:
            ipaddress.ip_address(host or "")
            is_ip = True
        except ValueError:
            pass
        name = _registrable_name(host) if host and not is_ip else None
        checks = _applicable_checks(asset, selected)
        ctx = CheckCtx(session=session, asset=asset, host=host,
                       name=name, timeout=timeout)
        for check in checks:
            if _cancelled(session, run):
                break
            stats["checks_total"] += 1
            stats["current"] = f"{asset.identifier}:{check.id}"
            session.flush()
            try:
                outcome = check.run(ctx)
                if outcome.result not in RESULTS:
                    outcome = Outcome(
                        "unable_to_verify",
                        detail=f"check returned invalid result "
                               f"'{outcome.result}'")
            except Exception as exc:  # noqa: BLE001 — check crash ≠ vuln
                unexpected += 1
                logger.exception("config check %s failed on %s",
                                 check.id, asset.identifier)
                outcome = Outcome(
                    "unable_to_verify",
                    detail=f"check error: {type(exc).__name__}",
                    evidence={"error": str(exc)[:200]},
                    confidence="low")
            _upsert_finding(session, run, asset, check, outcome)
            stats["checks_completed"] += 1
            stats["by_result"][outcome.result] = (
                stats["by_result"].get(outcome.result, 0) + 1)
            # new dict each write — reassigning the same object is not
            # detected as a change and silently drops the update
            run.stats_json = dict(stats)
            session.flush()
        if _cancelled(session, run):
            break

    stats["current"] = None
    stats["check_errors"] = unexpected
    run.stats_json = dict(stats)

    if _cancelled(session, run):
        run.status = "cancelled"
        run.finished_at = _now()
        _finish_assessment(session, run, "cancelled")
        sec.record_audit(
            session, run.project_id, "config_assessment_cancelled",
            "system", scope_id=run.scope_id,
            details={"run_id": run.id, "stats": stats})
    else:
        run.status = ("partial" if unexpected
                      or stats["checks_completed"]
                      < stats["checks_total"] else "completed")
        run.finished_at = _now()
        # assessment vocabulary has no "partial" — the authorized work
        # ran; per-check honesty lives in the findings/stats.
        _finish_assessment(session, run, "completed")
        sec.record_audit(
            session, run.project_id, "config_assessment_completed",
            "system", scope_id=run.scope_id,
            details={"run_id": run.id, "status": run.status,
                     "stats": stats})
    session.flush()
    return {"status": run.status, "stats": stats}


# ── finding status management ─────────────────────────────────────────────


def set_finding_status(session: Session,
                       finding: SecurityConfigFinding, *,
                       status: str,
                       suppression_reason: Optional[str] = None,
                       actor: str = "system") -> SecurityConfigFinding:
    if status not in FINDING_STATUSES:
        raise ConflictError(f"Invalid status '{status}'",
                            code="invalid_status")
    if status == "false_positive" and not (
            suppression_reason or "").strip():
        raise ConflictError(
            "suppression_reason is required for false_positive",
            code="reason_required")
    finding.status = status
    finding.suppression_reason = (
        (suppression_reason or "").strip() or None)
    session.flush()
    return finding

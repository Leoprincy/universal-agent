"""Stage 14.3 — vulnerability intelligence.

Correlates the authorized asset inventory's software components with
public vulnerability feeds (NVD, CISA KEV, OSV). All matching is
evidence-based: unknown versions stay unknown, insufficient evidence
never produces a "vulnerable" label, and every finding records its
source, confidence and state.

Feeds are fetched over plain HTTPS with per-source TTL caching
(``security_vuln_cache``), conservative rate limiting (NVD's
unauthenticated 5-requests/30s budget is enforced via a persisted
last-request timestamp), bounded retries, and honest failure recording
— a feed outage degrades the scan to ``partial``, never fabricates data.

No exploitation, no probing of targets: this module only queries public
vulnerability databases about software *names and versions*.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError, NotFoundError
from app.database.models import (
    SecurityAssessment,
    SecurityAuthorizationScope,
    SecurityFinding,
    SecurityInventoryAsset,
    SecuritySoftwareComponent,
    SecurityVulnCacheEntry,
    SecurityVulnScanRun,
)
from app.security import discovery as disc
from app.security import service as sec

logger = logging.getLogger(__name__)

# ── constants ─────────────────────────────────────────────────────────────

FEED_NVD = "nvd"
FEED_CISA_KEV = "cisa_kev"
FEED_OSV = "osv"

NVD_API_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
KEV_CATALOG_URL = (
    "https://www.cisa.gov/sites/default/files/feeds/"
    "known_exploited_vulnerabilities.json")
OSV_API_URL = "https://api.osv.dev/v1/query"
OSV_VULN_URL = "https://api.osv.dev/v1/vulns"

USER_AGENT = "UGA-VulnIntel/14.3 (authorized-security-research)"

# TTLs (seconds)
CACHE_TTL_NVD = 6 * 3600          # CVE data changes; 6h freshness
CACHE_TTL_CISA_KEV = 24 * 3600   # KEV catalog updates daily-ish
CACHE_TTL_OSV = 24 * 3600
CACHE_TTL_NVD_RATE = 3600        # rate-marker row TTL (housekeeping only)

MAX_COMPONENTS_PER_SCAN = 50
MAX_NVD_RESULTS_PER_QUERY = 1000   # hard cap per cached query
MAX_NVD_QUERIES_PER_RUN = 30       # feed-call budget per scan
NVD_PAGE_SIZE = 200
MAX_RETRIES = 2
RETRY_BACKOFF = (5.0, 15.0)

VULN_ASSESSMENT_TYPE = "vulnerability_intel"
VULN_SCAN_TYPE = "security_vuln_scan"

FINDING_STATES = ("confirmed", "probable", "potential",
                  "not_affected", "needs_verification")
FINDING_STATUSES = ("open", "suppressed", "resolved", "false_positive")
SEVERITY_ORDER = {"critical": 4, "high": 3, "medium": 2, "low": 1,
                  "none": 0, "unknown": -1}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ── feed cache ────────────────────────────────────────────────────────────


def _cache_get(session: Session, source: str, key: str,
               ttl_seconds: int) -> Optional[Any]:
    row = session.scalar(
        select(SecurityVulnCacheEntry).where(
            SecurityVulnCacheEntry.source == source,
            SecurityVulnCacheEntry.cache_key == key))
    if row is None or row.payload_json is None:
        return None
    fetched = _aware(row.fetched_at)
    if fetched is None or (_now() - fetched).total_seconds() > ttl_seconds:
        return None
    return row.payload_json.get("data")


def _cache_put(session: Session, source: str, key: str,
               data: Any) -> None:
    row = session.scalar(
        select(SecurityVulnCacheEntry).where(
            SecurityVulnCacheEntry.source == source,
            SecurityVulnCacheEntry.cache_key == key))
    payload = {"data": data}
    if row is None:
        session.add(SecurityVulnCacheEntry(
            id=str(uuid.uuid4()), source=source, cache_key=key,
            payload_json=payload))
    else:
        row.payload_json = payload
        row.fetched_at = _now()


def _http_json(method: str, url: str, *, params: Optional[dict] = None,
               json_body: Optional[dict] = None,
               headers: Optional[dict] = None) -> Any:
    """Bounded GET/POST with retries. Raises on persistent failure —
    callers record the failure honestly."""
    last_exc: Optional[Exception] = None
    timeout = get_settings().vuln_feed_timeout_seconds
    for attempt in range(MAX_RETRIES + 1):
        try:
            with httpx.Client(timeout=timeout,
                              headers={"User-Agent": USER_AGENT,
                                       **(headers or {})}) as client:
                if method == "POST":
                    r = client.post(url, params=params, json=json_body)
                else:
                    r = client.get(url, params=params)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise httpx.HTTPStatusError(
                        f"feed HTTP {r.status_code}", request=r.request,
                        response=r)
                r.raise_for_status()
                return r.json()
        except Exception as exc:  # noqa: BLE001 — retried below
            last_exc = exc
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_BACKOFF[min(attempt, len(RETRY_BACKOFF) - 1)])
    assert last_exc is not None
    raise last_exc


# ── feed fetchers ─────────────────────────────────────────────────────────


def fetch_cisa_kev(session: Session) -> dict[str, Any]:
    """CISA Known Exploited Vulnerabilities catalog → {cveID: entry}."""
    cached = _cache_get(session, FEED_CISA_KEV, "catalog",
                        CACHE_TTL_CISA_KEV)
    if cached is not None:
        return cached
    data = _http_json("GET", KEV_CATALOG_URL)
    vulns = data.get("vulnerabilities") or []
    catalog = {str(v.get("cveID")): v for v in vulns
               if isinstance(v, dict) and v.get("cveID")}
    _cache_put(session, FEED_CISA_KEV, "catalog", catalog)
    return catalog


def _nvd_throttle(session: Session) -> None:
    """Persisted last-request marker enforcing NVD's unauthenticated
    budget (~5 requests / 30s rolling → ≥6s spacing)."""
    settings = get_settings()
    interval = settings.vuln_nvd_min_interval_seconds
    if interval <= 0:
        return
    row = session.scalar(
        select(SecurityVulnCacheEntry).where(
            SecurityVulnCacheEntry.source == "nvd_rate",
            SecurityVulnCacheEntry.cache_key == "last_request"))
    last = _aware(row.fetched_at) if row else None
    if last is not None:
        elapsed = (_now() - last).total_seconds()
        if elapsed < interval:
            time.sleep(min(interval - elapsed, 10.0))
    _cache_put(session, "nvd_rate", "last_request", {"ok": True})


def _nvd_query(session: Session, params: dict[str, Any],
               cache_key: str) -> list[dict[str, Any]]:
    cached = _cache_get(session, FEED_NVD, cache_key, CACHE_TTL_NVD)
    if cached is not None:
        return cached
    settings = get_settings()
    headers = {}
    if settings.nvd_api_key:
        headers["apiKey"] = settings.nvd_api_key.get_secret_value()
    collected: list[dict[str, Any]] = []
    start = 0
    total = None
    while True:
        _nvd_throttle(session)
        page_params = dict(params)
        page_params["startIndex"] = start
        page_params["resultsPerPage"] = NVD_PAGE_SIZE
        data = _http_json("GET", NVD_API_URL, params=page_params,
                          headers=headers)
        if total is None:
            total = int(data.get("totalResults") or 0)
        for v in (data.get("vulnerabilities") or []):
            cve = v.get("cve") if isinstance(v, dict) else None
            if isinstance(cve, dict):
                collected.append(cve)
        start += NVD_PAGE_SIZE
        if (not collected or start >= (total or 0)
                or len(collected) >= MAX_NVD_RESULTS_PER_QUERY
                or start >= MAX_NVD_RESULTS_PER_QUERY):
            break
    vulns = collected[:MAX_NVD_RESULTS_PER_QUERY]
    _cache_put(session, FEED_NVD, cache_key, vulns)
    return vulns


_CPE_VERSION_SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._~+\-]*$")


def _cpe_version_token(version: Optional[str]) -> str:
    """Version usable inside a CPE 2.3 formatted string, else ``*``."""
    v = (version or "").strip()
    if v.lower().startswith("v"):
        v = v[1:]
    return v if _CPE_VERSION_SAFE.match(v) else "*"


def fetch_nvd_cves(session: Session, product: str,
                   vendor: Optional[str] = None,
                   version: Optional[str] = None) -> list[dict[str, Any]]:
    """NVD lookup → raw CVE objects (cached, paginated).

    Uses ``virtualMatchString`` with a CPE 2.3 binding scoped to
    vendor/product and — when the component version is known — that
    exact version, so NVD returns only CVEs whose configurations match
    (its own version-range evaluation). Unknown versions query the
    product with a wildcard and rely on client-side ambiguity handling.
    Falls back to keyword search when vendor is unknown.
    """
    prod = _norm_token(product)
    vend = _norm_token(vendor)
    if vend and prod:
        ver = _cpe_version_token(version)
        vms = ":".join(["cpe", "2.3", "a", vend, prod, ver]
                       + ["*"] * 7)
        vulns = _nvd_query(
            session,
            {"virtualMatchString": vms},
            f"cpe:{vend}:{prod}:{ver}")
        if vulns:
            return vulns
    return _nvd_query(
        session,
        {"keywordSearch": product},
        f"kw:{product.strip().lower()}")


def fetch_osv(session: Session, name: str, ecosystem: str,
              version: Optional[str]) -> list[dict[str, Any]]:
    """OSV query → list of raw vulnerability objects (cached)."""
    key = f"{ecosystem}:{name}:{version or '*'}"
    cached = _cache_get(session, FEED_OSV, key, CACHE_TTL_OSV)
    if cached is not None:
        return cached
    body: dict[str, Any] = {
        "package": {"name": name, "ecosystem": ecosystem}}
    if version:
        body["version"] = version
    data = _http_json("POST", OSV_API_URL, json_body=body)
    vulns = data.get("vulns") or []
    _cache_put(session, FEED_OSV, key, vulns)
    return vulns


def fetch_nvd_cve(session: Session, cve_id: str) -> Optional[dict[str, Any]]:
    """Single CVE lookup via NVD cveId param (cached 6h)."""
    cve_id = cve_id.strip().upper()
    if not re.fullmatch(r"CVE-\d{4}-\d{4,}", cve_id):
        return None
    cached = _cache_get(session, FEED_NVD, f"cve:{cve_id}",
                        CACHE_TTL_NVD)
    if cached is not None:
        return cached
    _nvd_throttle(session)
    settings = get_settings()
    headers = {}
    if settings.nvd_api_key:
        headers["apiKey"] = settings.nvd_api_key.get_secret_value()
    try:
        data = _http_json(
            "GET", NVD_API_URL,
            params={"cveId": cve_id}, headers=headers)
    except Exception as exc:  # noqa: BLE001 — 404/no match → None
        logger.info("NVD cveId lookup failed for %s: %s", cve_id, exc)
        return None
    vulns = [
        v.get("cve") for v in (data.get("vulnerabilities") or [])
        if isinstance(v, dict) and isinstance(v.get("cve"), dict)]
    cve = vulns[0] if vulns else None
    if cve is not None:
        _cache_put(session, FEED_NVD, f"cve:{cve_id}", cve)
    return cve


def fetch_osv_vuln_detail(session: Session,
                          vuln_id: str) -> Optional[dict[str, Any]]:
    """Single OSV vulnerability by id (cached 24h)."""
    vuln_id = vuln_id.strip()
    if not vuln_id:
        return None
    cached = _cache_get(session, FEED_OSV, f"vuln:{vuln_id}",
                        CACHE_TTL_OSV)
    if cached is not None:
        return cached
    try:
        data = _http_json("GET", f"{OSV_VULN_URL}/{vuln_id}")
    except Exception as exc:  # noqa: BLE001
        logger.info("OSV detail lookup failed for %s: %s", vuln_id, exc)
        return None
    if isinstance(data, dict) and data.get("id"):
        _cache_put(session, FEED_OSV, f"vuln:{vuln_id}", data)
        return data
    return None


# ── version comparison ────────────────────────────────────────────────────

_VER_SPLIT = re.compile(r"[.\-_+]")


def _version_key(version: str) -> tuple:
    """Comparable key for dotted versions. Numeric segments compare as
    ints; non-numeric fall back to string; pre-release suffixes sort
    before the release itself."""
    v = version.strip().lower().lstrip("v")
    if v in ("*", "", "-"):
        return ()
    main, _, pre = v.partition("-")
    parts = []
    for seg in _VER_SPLIT.split(main):
        if not seg:
            continue
        parts.append((0, int(seg)) if seg.isdigit()
                     else (1, seg))
    key: list[Any] = [tuple(parts)]
    # a pre-release sorts before the same release without one
    key.append((0, pre) if pre else (1, ""))
    return tuple(key)


def _cmp_versions(a: str, b: str) -> int:
    ka, kb = _version_key(a), _version_key(b)
    return (ka > kb) - (ka < kb)


def _bound_usable(bound: Optional[str]) -> Optional[str]:
    """Normalize a range bound: None/empty/wildcard → unbounded;
    non-version-like → raise ValueError (caller treats as ambiguous)."""
    if bound is None:
        return None
    b = str(bound).strip()
    if b in ("", "*", "-"):
        return None
    if not re.match(r"^[vV]?\d", b):
        raise ValueError(f"unparsable version bound {bound!r}")
    return b


def version_in_range(
    version: str,
    *,
    start_inc: Optional[str] = None,
    start_exc: Optional[str] = None,
    end_inc: Optional[str] = None,
    end_exc: Optional[str] = None,
) -> Optional[bool]:
    """True/False when decidable; None when the range is ambiguous."""
    if not version or not re.match(r"^[vV]?\d", str(version).strip()):
        return None
    try:
        si = _bound_usable(start_inc)
        se = _bound_usable(start_exc)
        ei = _bound_usable(end_inc)
        ee = _bound_usable(end_exc)
        if si and _cmp_versions(version, si) < 0:
            return False
        if se and _cmp_versions(version, se) <= 0:
            return False
        if ei and _cmp_versions(version, ei) > 0:
            return False
        if ee and _cmp_versions(version, ee) >= 0:
            return False
        return True
    except Exception:  # noqa: BLE001 — unparsable bound → ambiguous
        return None


# ── CPE / product matching ────────────────────────────────────────────────

_CPE_RE = re.compile(r"^cpe:2\.3:([^:]+):([^:]*):([^:]*):([^:]*)")


def _norm_token(s: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _parse_cpe(criteria: str) -> Optional[dict[str, str]]:
    m = _CPE_RE.match(criteria or "")
    if not m:
        return None
    part, vendor, product, cpe_version = m.groups()
    return {"part": part, "vendor": vendor, "product": product,
            "version": cpe_version}


def _product_matches(comp_product: str, comp_component: Optional[str],
                     cpe_product: str) -> bool:
    """Conservative product equality — substring containment only when
    one side is a clear token of the other (len>=4 guards 'os'/'go')."""
    a, b = _norm_token(comp_product), _norm_token(cpe_product)
    c = _norm_token(comp_component)
    if not a or not b:
        return False
    if a == b or (c and c == b):
        return True
    if len(a) >= 4 and a in b:
        return True
    if len(b) >= 4 and b in a:
        return True
    return bool(c and len(c) >= 4 and (c in b or b in c))


def _vendor_compatible(comp_vendor: Optional[str],
                       cpe_vendor: str) -> bool:
    """Vendor names differ wildly across feeds; only hard mismatches
    (both known, neither contains the other) weaken the match."""
    a, b = _norm_token(comp_vendor), _norm_token(cpe_vendor)
    if not a or not b or a == b:
        return True
    if a in b or b in a:
        return True
    return False  # both known and unrelated → likely different product line


def _iter_cpe_matches(cve: dict[str, Any]):
    """Yield every cpeMatch dict across (possibly nested) config nodes."""
    for cfg in cve.get("configurations") or []:
        nodes = list(cfg.get("nodes") or [])
        while nodes:
            node = nodes.pop()
            nodes.extend(node.get("children") or [])
            for cm in node.get("cpeMatch") or []:
                if isinstance(cm, dict):
                    yield cm


def _nvd_severity(cve: dict[str, Any]) -> tuple[str, Optional[float]]:
    metrics = cve.get("metrics") or {}
    best_label, best_score = "unknown", None
    for key in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30",
                "cvssMetricV2"):
        for m in metrics.get(key) or []:
            data = m.get("cvssData") or {}
            score = data.get("baseScore")
            label = (data.get("baseSeverity")
                     or m.get("baseSeverity") or "").lower()
            if isinstance(score, (int, float)):
                if best_score is None or score > best_score:
                    best_score = float(score)
                    best_label = label or "unknown"
    if best_label in ("", "unknown") and best_score is not None:
        best_label = ("critical" if best_score >= 9 else
                      "high" if best_score >= 7 else
                      "medium" if best_score >= 4 else
                      "low" if best_score >= 0 else "unknown")
    return best_label if best_label in SEVERITY_ORDER else "unknown", \
        best_score


def _nvd_published(cve: dict[str, Any]) -> tuple[Optional[datetime],
                                              Optional[datetime]]:
    def _p(s):
        try:
            return datetime.fromisoformat(
                str(s).replace("Z", "+00:00")) if s else None
        except ValueError:
            return None
    return _p(cve.get("published")), _p(cve.get("lastModified"))


def _nvd_description(cve: dict[str, Any]) -> Optional[str]:
    for d in cve.get("descriptions") or []:
        if d.get("lang") == "en" and d.get("value"):
            return str(d["value"])[:2000]
    return None


def _vendor_refs(cve: dict[str, Any]) -> list[dict[str, str]]:
    out = []
    for ref in cve.get("references") or []:
        tags = {str(t).lower() for t in ref.get("tags") or []}
        if tags & {"vendor advisory", "patch", "mitigation",
                   "third party advisory"}:
            out.append({"url": ref.get("url"), "tags": ref.get("tags")})
    return out[:10]


# ── finding upsert ────────────────────────────────────────────────────────


def _upsert_finding(
    session: Session, project_id: str, *,
    asset: SecurityInventoryAsset,
    component: Optional[SecuritySoftwareComponent],
    vuln_id: str, cve_id: Optional[str], title: Optional[str],
    state: str, confidence: str, severity: str,
    cvss_score: Optional[float], cisa_kev: bool,
    affected_version: Optional[str], remediation: list,
    evidence: dict[str, Any], source: str,
    source_url: Optional[str],
    published_at: Optional[datetime], modified_at: Optional[datetime],
) -> SecurityFinding:
    """Dedup on (project, asset, vuln_id): refresh mutable fields,
    never resurrect a suppressed/resolved row's status."""
    f = session.scalar(
        select(SecurityFinding).where(
            SecurityFinding.project_id == project_id,
            SecurityFinding.asset_id == asset.id,
            SecurityFinding.vuln_id == vuln_id))
    now = _now()
    if f is None:
        f = SecurityFinding(
            id=str(uuid.uuid4()), project_id=project_id,
            asset_id=asset.id,
            component_id=component.id if component else None,
            cve_id=cve_id or vuln_id, vuln_id=vuln_id,
            discovered_at=now)
        session.add(f)
    f.title = title or f.title
    f.state = state
    f.confidence = confidence
    f.severity = severity
    f.cvss_score = cvss_score
    f.cisa_kev = cisa_kev
    f.affected_version = affected_version
    f.remediation_json = remediation or None
    f.evidence_json = evidence
    f.source = source
    f.source_url = source_url
    f.published_at = published_at or f.published_at
    f.modified_at = modified_at or f.modified_at
    f.last_checked_at = now
    session.flush()
    return f


# ── software component registry ───────────────────────────────────────────


def add_component(
    session: Session, project_id: str, *,
    asset: SecurityInventoryAsset,
    product: str, vendor: Optional[str] = None,
    component: Optional[str] = None,
    version: Optional[str] = None,
    ecosystem: Optional[str] = None,
    version_confidence: str = "unknown",
    detection_source: str = "manual",
    evidence: Optional[dict[str, Any]] = None,
    actor: str = "system",
) -> SecuritySoftwareComponent:
    """Register identified software on an asset. A version requires
    explicit evidence — callers pass confidence accordingly; unknown
    stays NULL."""
    if version_confidence not in ("high", "medium", "low", "unknown"):
        raise ConflictError("Invalid version_confidence",
                            code="invalid_confidence")
    comp = SecuritySoftwareComponent(
        id=str(uuid.uuid4()), project_id=project_id, asset_id=asset.id,
        vendor=(vendor or "").strip() or None,
        product=product.strip(),
        component=(component or "").strip() or None,
        version=(version or "").strip() or None,
        ecosystem=(ecosystem or "").strip().lower() or None,
        version_confidence=version_confidence,
        detection_source=detection_source.strip()[:60] or "manual",
        evidence_json=evidence, created_by=actor)
    session.add(comp)
    session.flush()
    return comp


# ── scan orchestration ────────────────────────────────────────────────────


def request_vuln_scan(
    session: Session, project_id: str, *,
    scope_id: str,
    component_ids: Optional[list[str]] = None,
    actor: str = "default",
) -> SecurityVulnScanRun:
    """Create an authorized vulnerability-intelligence scan.

    Gate: one ``vulnerability_intel`` SecurityAssessment through the
    Stage 14.1 engine; targets are the identifiers of the assets owning
    the components to be scanned. Components on out-of-scope assets are
    excluded at execution time.
    """
    scope = session.get(SecurityAuthorizationScope, scope_id)
    if scope is None or scope.project_id != project_id:
        raise NotFoundError("Authorization scope not found")

    q = select(SecuritySoftwareComponent).where(
        SecuritySoftwareComponent.project_id == project_id)
    if component_ids:
        q = q.where(SecuritySoftwareComponent.id.in_(component_ids))
    all_components = session.scalars(q).all()
    if not all_components:
        raise ConflictError("No software components to scan",
                            code="empty_components")
    if len(all_components) > MAX_COMPONENTS_PER_SCAN:
        raise ConflictError(
            f"At most {MAX_COMPONENTS_PER_SCAN} components per scan",
            code="too_many_components")

    # Only components on assets tied to this scope enter the run —
    # out-of-scope components are excluded up front (never scanned).
    asset_rows = session.scalars(
        select(SecurityInventoryAsset).where(
            SecurityInventoryAsset.id.in_(
                {c.asset_id for c in all_components}))).all()
    asset_by_id = {a.id: a for a in asset_rows}
    components = [
        c for c in all_components
        if (a := asset_by_id.get(c.asset_id)) is not None
        and _component_in_scope(session, project_id, scope, a)]
    if not components:
        raise ConflictError(
            "No components on in-scope assets to scan",
            code="no_in_scope_components")

    # assets owning those components → assessment targets
    assets = [asset_by_id[c.asset_id] for c in components]
    targets = sorted({a.identifier for a in assets})

    assessment, decision = sec.request_assessment(
        session, project_id, scope_id=scope_id,
        assessment_type=VULN_SCAN_TYPE, targets=targets,
        actor=actor,
        notes=f"vuln scan {len(components)} components "
              f"on {len(assets)} assets")

    run = SecurityVulnScanRun(
        id=str(uuid.uuid4()), project_id=project_id, scope_id=scope_id,
        assessment_ids_json={"assessment_id": assessment.id},
        component_ids_json=[c.id for c in components],
        status="authorized" if decision["allowed"] else "blocked",
        requested_by=actor)
    if run.status == "blocked":
        run.error = f"vulnerability scan not permitted: {decision['reason']}"
        run.finished_at = _now()
        assessment.status = "blocked"
        assessment.finished_at = _now()
    session.add(run)
    sec.record_audit(
        session, project_id, "vuln_scan_requested", actor,
        scope_id=scope_id,
        details={"run_id": run.id, "components": len(components),
                 "assets": len(assets), "status": run.status})
    session.flush()
    return run


def cancel_vuln_scan(session: Session, run: SecurityVulnScanRun,
                     actor: str) -> SecurityVulnScanRun:
    if run.status in ("completed", "partial", "failed", "blocked",
                      "cancelled"):
        raise ConflictError(
            f"Cannot cancel scan in status '{run.status}'",
            code="invalid_scan_transition")
    run.cancel_requested_at = _now()
    run.cancel_requested_by = actor
    if run.status == "requested":
        run.status = "cancelled"
        run.finished_at = _now()
    session.flush()
    return run


def _cancelled(session: Session, run: SecurityVulnScanRun) -> bool:
    # Targeted column read — session.expire(run) discards pending
    # attribute changes on the run row.
    return session.scalar(
        select(SecurityVulnScanRun.cancel_requested_at)
        .where(SecurityVulnScanRun.id == run.id)) is not None


def _finish_assessment(session: Session, run: SecurityVulnScanRun,
                       status: str) -> None:
    aid = (run.assessment_ids_json or {}).get("assessment_id")
    if not aid:
        return
    a = session.get(SecurityAssessment, aid)
    if a is not None and a.status in ("requested", "authorized", "running"):
        a.status = status
        a.finished_at = _now()


def _component_in_scope(session: Session, project_id: str,
                         scope: SecurityAuthorizationScope,
                         asset: SecurityInventoryAsset) -> bool:
    """Component scannable only when its asset is tied to this scope:
    either the asset was observed under it (asset.scope_id) or its
    identifier matches an authorized target."""
    if asset.scope_id == scope.id:
        return True
    return disc.identifier_in_scope(session, project_id, scope,
                                    asset.identifier)


# ── matching ──────────────────────────────────────────────────────────────


def _match_nvd_cve(session: Session, comp: SecuritySoftwareComponent,
                   cve: dict[str, Any], kev: dict[str, Any],
                   stats: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Decide whether an NVD CVE applies to this component. Returns
    finding fields or None when no cpeMatch relates to the product."""
    cve_id = str(cve.get("id") or "")
    if not cve_id.upper().startswith("CVE-"):
        return None
    matched_any = False
    range_evaluated = False
    in_range = False
    range_ambiguous = False
    matched_desc = ""
    vendor_ok = True

    for cm in _iter_cpe_matches(cve):
        parsed = _parse_cpe(str(cm.get("criteria") or ""))
        if not parsed or parsed["part"] != "a":
            continue
        if not _product_matches(comp.product, comp.component,
                                parsed["product"]):
            continue
        if not _vendor_compatible(comp.vendor, parsed["vendor"]):
            vendor_ok = False
            continue
        if not cm.get("vulnerable", True):
            continue
        matched_any = True

        cpe_ver = (parsed.get("version") or "").strip()
        if cpe_ver not in ("*", "-", ""):
            # NVD often pins the affected version inside the CPE
            # criteria itself — treat as an exact-version entry.
            if not comp.version:
                range_ambiguous = True
                continue
            try:
                exact = _cmp_versions(comp.version, cpe_ver) == 0
            except Exception:  # noqa: BLE001
                range_ambiguous = True
                continue
            range_evaluated = True
            if exact:
                in_range = True
                matched_desc = f"{parsed['product']} =={cpe_ver}"
                break
            continue

        # wildcard CPE version → use explicit start/end bounds; a
        # completely unbounded entry is ambiguous, not "all versions".
        bounds = [cm.get(k) for k in (
            "versionStartIncluding", "versionStartExcluding",
            "versionEndIncluding", "versionEndExcluding")]
        if all(b in (None, "", "*", "-") for b in bounds):
            range_ambiguous = True
            continue
        res = version_in_range(
            comp.version or "",
            start_inc=cm.get("versionStartIncluding"),
            start_exc=cm.get("versionStartExcluding"),
            end_inc=cm.get("versionEndIncluding"),
            end_exc=cm.get("versionEndExcluding"))
        if res is None:
            range_ambiguous = True
        else:
            range_evaluated = True
            if res:
                in_range = True
                matched_desc = (
                    f"{parsed['product']} "
                    f"[{cm.get('versionStartIncluding') or '*'} .. "
                    f"{cm.get('versionEndIncluding') or '*'}]")
                break

    if not matched_any:
        return None

    severity, cvss = _nvd_severity(cve)
    kev_entry = kev.get(cve_id)
    cisa_kev = kev_entry is not None
    published, modified = _nvd_published(cve)
    refs = _vendor_refs(cve)
    if kev_entry:
        refs = refs + [{"url": KEV_CATALOG_URL,
                        "tags": ["CISA KEV"]}]

    # state decision — evidence first, never overclaim
    if comp.version:
        if in_range:
            state = ("confirmed" if vendor_ok
                     and comp.version_confidence in ("high", "medium")
                     else "probable")
        elif range_evaluated and not range_ambiguous:
            state = "not_affected"
        else:
            state = "potential"
    else:
        state = "needs_verification"

    confidence = ("high" if state == "confirmed"
                  else "medium" if state in ("probable", "potential")
                  else "low")
    stats["nvd_cve_matches"] = stats.get("nvd_cve_matches", 0) + 1
    return {
        "vuln_id": cve_id, "cve_id": cve_id,
        "title": _nvd_description(cve), "state": state,
        "confidence": confidence, "severity": severity,
        "cvss_score": cvss, "cisa_kev": cisa_kev,
        "affected_version": matched_desc or comp.version,
        "remediation": refs,
        "evidence": {
            "feed": "nvd", "keyword": comp.product,
            "component": f"{comp.vendor or ''} {comp.product} "
                         f"{comp.version or ''}".strip(),
            "version_confidence": comp.version_confidence,
            "cpe_match": matched_desc or None,
            "vendor_compatible": vendor_ok,
        },
        "source": "nvd",
        "source_url": f"https://nvd.nist.gov/vuln/detail/{cve_id}",
        "published_at": published, "modified_at": modified,
    }


def _match_osv_vuln(comp: SecuritySoftwareComponent,
                    vuln: dict[str, Any],
                    stats: dict[str, Any]) -> Optional[dict[str, Any]]:
    """OSV vuln → finding fields when the component's version falls in
    an affected range (or version unknown → needs_verification)."""
    vid = str(vuln.get("id") or "")
    if not vid:
        return None
    aliases = vuln.get("aliases") or []
    cve_id = next((a for a in aliases if str(a).upper().startswith("CVE-")),
                  vid if vid.upper().startswith("CVE-") else None)

    affected = vuln.get("affected") or []
    pkg_name = comp.component or comp.product
    # only consider affected entries for our package/ecosystem
    relevant = []
    for aff in affected:
        pkg = aff.get("package") or {}
        if pkg.get("name") and _norm_token(pkg["name"]) != _norm_token(pkg_name):
            continue
        eco = (pkg.get("ecosystem") or "").lower()
        if comp.ecosystem and eco and eco != comp.ecosystem:
            continue
        relevant.append(aff)
    if not relevant:
        return None

    in_range = False
    range_evaluated = False
    range_ambiguous = False
    affected_desc = ""
    for aff in relevant:
        for rng in aff.get("ranges") or []:
            events = rng.get("events") or []
            # collect introduced/fixed boundaries
            lo = hi = None
            lo_exc = hi_exc = False
            for ev in events:
                if "introduced" in ev:
                    lo, lo_exc = ev["introduced"], False
                if "fixed" in ev:
                    hi, hi_exc = ev["fixed"], True
            res = version_in_range(
                comp.version or "",
                start_exc=lo if lo_exc else None,
                start_inc=None if lo_exc else lo,
                end_exc=hi if hi_exc else None,
                end_inc=None if hi_exc else hi)
            if res is None:
                range_ambiguous = True
            else:
                range_evaluated = True
                if res:
                    in_range = True
                    affected_desc = f"{lo or '*'} .. {hi or '*'}"
                    break
        if in_range:
            break

    # severity from OSV (CVSS vector or database severity)
    severity, cvss = "unknown", None
    sev = vuln.get("severity") or []
    for s in sev:
        if s.get("type") == "CVSS_V3" or s.get("score"):
            try:
                cvss = float(str(s.get("score")).split(":")[-1])
            except (ValueError, IndexError):
                pass
    db_sev = ((vuln.get("database_specific") or {}).get("severity")
              or "").lower()
    if db_sev in SEVERITY_ORDER:
        severity = db_sev
    elif cvss is not None:
        severity = ("critical" if cvss >= 9 else "high" if cvss >= 7
                    else "medium" if cvss >= 4 else "low")

    if comp.version:
        if in_range:
            state = ("confirmed" if comp.version_confidence
                     in ("high", "medium") else "probable")
        elif range_evaluated and not range_ambiguous:
            state = "not_affected"
        else:
            state = "potential"
    else:
        state = "needs_verification"

    confidence = ("high" if state == "confirmed"
                  else "medium" if state in ("probable", "potential")
                  else "low")
    stats["osv_matches"] = stats.get("osv_matches", 0) + 1
    summary = (vuln.get("summary") or "")[:2000] or None
    return {
        "vuln_id": vid, "cve_id": cve_id,
        "title": summary, "state": state, "confidence": confidence,
        "severity": severity, "cvss_score": cvss,
        "cisa_kev": False,
        "affected_version": affected_desc or comp.version,
        "remediation": [{"url": r.get("url")}
                        for r in (vuln.get("references") or [])[:5]
                        if isinstance(r, dict) and r.get("url")],
        "evidence": {
            "feed": "osv", "ecosystem": comp.ecosystem,
            "package": pkg_name, "component_version": comp.version,
            "version_confidence": comp.version_confidence,
            "affected_range": affected_desc or None,
        },
        "source": "osv",
        "source_url": f"https://osv.dev/vulnerability/{vid}",
        "published_at": None, "modified_at": None,
    }


def execute_vuln_scan(session: Session, run_id: str,
                      job_id: Optional[str] = None) -> dict[str, Any]:
    """Execute an authorized vulnerability-intelligence scan.

    Feeds are public data; cancellation is observed between components;
    feed failures are recorded per-source and degrade the run to
    ``partial`` rather than fabricating results.
    """
    run = session.get(SecurityVulnScanRun, run_id)
    if run is None:
        raise NotFoundError("Vulnerability scan run not found")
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
            session, run.project_id, "vuln_scan_blocked", "system",
            scope_id=run.scope_id,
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

    # execution-time revalidation (defense in depth)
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

    comp_ids = run.component_ids_json or []
    components = session.scalars(
        select(SecuritySoftwareComponent).where(
            SecuritySoftwareComponent.id.in_(comp_ids))).all()

    stats: dict[str, Any] = {
        "components_scanned": 0, "components_skipped_oos": 0,
        "findings_created": 0, "findings_updated": 0,
        "feed_errors": {}, "nvd_cve_matches": 0, "osv_matches": 0,
        "nvd_queries": 0,
    }

    # load KEV once (shared across components)
    kev: dict[str, Any] = {}
    kev_ok = True
    try:
        kev = fetch_cisa_kev(session)
        stats["kev_entries"] = len(kev)
    except Exception as exc:  # noqa: BLE001
        kev_ok = False
        stats["feed_errors"]["cisa_kev"] = str(exc)[:200]
        logger.warning("KEV fetch failed: %s", exc)

    # group components by product+vendor+version so each NVD query is
    # version-scoped (NVD evaluates ranges server-side); bounded by a
    # per-run feed-call budget.
    by_product: dict[tuple[str, str, str],
                     list[SecuritySoftwareComponent]] = {}
    for comp in components:
        asset = session.get(SecurityInventoryAsset, comp.asset_id)
        if asset is None or not _component_in_scope(
                session, run.project_id, scope, asset):
            stats["components_skipped_oos"] += 1
            continue
        key = (_norm_token(comp.product) or comp.product.lower(),
               _norm_token(comp.vendor),
               _norm_token(comp.version))
        by_product.setdefault(key, []).append(comp)

    groups = list(by_product.items())
    stats["product_groups_total"] = len(groups)
    nvd_queries = 0

    nvd_ok = True
    nvd_failures = 0
    for gidx, ((pkey, vend_key, ver_key), comps) in enumerate(groups):
        if nvd_queries >= MAX_NVD_QUERIES_PER_RUN:
            stats["nvd_queries_skipped"] = (
                stats.get("nvd_queries_skipped", 0)
                + sum(len(v) for _, v in groups[gidx:]))
            break
        if _cancelled(session, run):
            break
        representative = comps[0]
        # version token for the feed query — comps in a group share the
        # normalized version, so any representative works.
        query_version = next(
            (c.version for c in comps if c.version), None)
        cves: list[dict[str, Any]] = []
        try:
            cves = fetch_nvd_cves(session, representative.product,
                                  vendor=representative.vendor,
                                  version=query_version)
            nvd_queries += 1
            nvd_failures = 0
        except Exception as exc:  # noqa: BLE001
            nvd_ok = False
            nvd_failures += 1
            stats["feed_errors"]["nvd"] = str(exc)[:200]
            logger.warning("NVD fetch failed for %s: %s",
                           representative.product, exc)
            if nvd_failures >= 2:
                break  # feed likely down — don't retry every product
            continue
        for cve in cves:
            for comp in comps:
                asset = session.get(SecurityInventoryAsset, comp.asset_id)
                if asset is None:
                    continue
                try:
                    m = _match_nvd_cve(session, comp, cve, kev, stats)
                except Exception:  # noqa: BLE001 — one bad CVE ≠ scan fail
                    logger.exception("NVD match error on %s", cve.get("id"))
                    continue
                if m is None:
                    continue
                existed = session.scalar(
                    select(func.count()).select_from(SecurityFinding)
                    .where(SecurityFinding.project_id == run.project_id,
                           SecurityFinding.asset_id == asset.id,
                           SecurityFinding.vuln_id == m["vuln_id"]))
                _upsert_finding(
                    session, run.project_id, asset=asset, component=comp,
                    **{k: v for k, v in m.items()
                       if k not in ("vuln_id", "cve_id")},
                    vuln_id=m["vuln_id"], cve_id=m["cve_id"])
                if existed:
                    stats["findings_updated"] += 1
                else:
                    stats["findings_created"] += 1
        stats["components_scanned"] += len(comps)
    stats["nvd_queries"] = nvd_queries

    # OSV for components declaring ecosystem+package name
    for comp in components:
        if _cancelled(session, run):
            break
        if not comp.ecosystem:
            continue
        asset = session.get(SecurityInventoryAsset, comp.asset_id)
        if asset is None or not _component_in_scope(
                session, run.project_id, scope, asset):
            continue
        pkg = comp.component or comp.product
        try:
            vulns = fetch_osv(session, pkg, comp.ecosystem, comp.version)
        except Exception as exc:  # noqa: BLE001
            stats["feed_errors"]["osv"] = str(exc)[:200]
            logger.warning("OSV fetch failed for %s: %s", pkg, exc)
            continue
        for vuln in vulns:
            try:
                m = _match_osv_vuln(comp, vuln, stats)
            except Exception:  # noqa: BLE001
                logger.exception("OSV match error on %s",
                                 vuln.get("id"))
                continue
            if m is None:
                continue
            existed = session.scalar(
                select(func.count()).select_from(SecurityFinding)
                .where(SecurityFinding.project_id == run.project_id,
                       SecurityFinding.asset_id == asset.id,
                       SecurityFinding.vuln_id == m["vuln_id"]))
            _upsert_finding(
                session, run.project_id, asset=asset, component=comp,
                **{k: v for k, v in m.items()
                   if k not in ("vuln_id", "cve_id")},
                vuln_id=m["vuln_id"], cve_id=m["cve_id"])
            if existed:
                stats["findings_updated"] += 1
            else:
                stats["findings_created"] += 1

    session.flush()

    if _cancelled(session, run):
        run.status = "cancelled"
        run.stats_json = dict(stats)
        run.finished_at = _now()
        _finish_assessment(session, run, "cancelled")
        sec.record_audit(
            session, run.project_id, "vuln_scan_cancelled", "system",
            scope_id=run.scope_id,
            details={"run_id": run.id, "stats": stats})
        session.flush()
        return {"status": "cancelled", "stats": stats}

    feed_failures = len(stats["feed_errors"])
    run.stats_json = dict(stats)
    # "completed" with zero findings is still completed — the scan ran.
    run.status = "partial" if feed_failures or not kev_ok else "completed"
    run.finished_at = _now()
    _finish_assessment(session, run, "completed")
    sec.record_audit(
        session, run.project_id, "vuln_scan_completed", "system",
        scope_id=run.scope_id,
        details={"run_id": run.id, "stats": stats,
                 "status": run.status})
    session.flush()
    return {"status": run.status, "stats": stats}

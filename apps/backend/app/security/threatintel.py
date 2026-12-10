"""Stage 14.5 — threat & attack-surface intelligence.

Ingests public, structured threat-intelligence feeds (CISA KEV,
abuse.ch URLhaus, abuse.ch Feodo Tracker), normalizes them into
project-scoped indicators of compromise, and correlates them against
the authorized asset inventory, software components and vulnerability
findings from Stages 14.2–14.4.

Defensive only: this module fetches *public* feeds and reads already-
authorized inventory. It never contacts asset infrastructure, never
executes feed content, and never claims an asset is compromised —
alerts report that intelligence *matched* authorized infrastructure.

Feed content is untrusted input: values are normalized, control
characters stripped, payloads truncated, and raw context stored
sanitized. Feed outages degrade a run to ``partial`` honestly.
"""

from __future__ import annotations

import csv
import hashlib
import io
import ipaddress
import json as _json
import logging
import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional
from urllib.parse import urlparse

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError, NotFoundError
from app.database.models import (
    SecurityAssetRelationship,
    SecurityConfigFinding,
    SecurityFinding,
    SecurityInventoryAsset,
    SecuritySoftwareComponent,
    SecurityThreatAlert,
    SecurityThreatIndicator,
    SecurityThreatSyncRun,
    SecurityVulnCacheEntry,
)
from app.security import discovery as disc
from app.security import service as sec
from app.security import vulnintel

logger = logging.getLogger(__name__)

# ── constants ─────────────────────────────────────────────────────────────

FEED_CISA_KEV = "cisa_kev"
FEED_URLHAUS = "urlhaus"
FEED_FEODO = "feodo"

URLHAUS_URL = ("https://urlhaus-api.abuse.ch/v1/urls/recent/"
               "limit/100/")
ET_COMPROMISED_URL = (
    "https://rules.emergingthreats.net/blockrules/"
    "compromised-ips.txt")
FEED_ET = "et_compromised"
FEODO_URL = ("https://feodotracker.abuse.ch/downloads/"
             "ipblocklist.csv")

USER_AGENT = "UGA-ThreatIntel/14.5 (defensive-research)"

CACHE_TTL_URLHAUS = 6 * 3600
CACHE_TTL_FEODO = 6 * 3600
MAX_RETRIES = 2
RETRY_BACKOFF = (5.0, 15.0)

# Per-feed bounds — feeds are untrusted; never ingest unbounded.
MAX_INDICATORS_PER_FEED = 5000
MAX_RAW_BYTES = 200_000          # raw_json truncation budget
MAX_CTX_STRING = 300
MAX_CTX_KEYS = 20

# How long an indicator stays "active" without being re-observed.
SOURCE_TTL_DAYS = {
    FEED_CISA_KEV: 90,     # KEV entries persist until fixed
    FEED_URLHAUS: 7,       # URLhaus entries churn quickly
    FEED_FEODO: 7,
    FEED_ET: 30,           # ET blocklist refreshes ~daily
}

INDICATOR_TYPES = ("ip", "domain", "url", "hash", "cve", "other")
ALERT_MATCH_TYPES = ("direct", "contextual", "weak")
ALERT_STATUSES = ("open", "acknowledged", "suppressed", "resolved",
                  "false_positive")
ALERT_SEVERITIES = ("critical", "high", "medium", "low", "info")
CONFIDENCES = ("high", "medium", "low")

_HASH_RE = re.compile(r"^[a-f0-9]{32}$|^[a-f0-9]{40}$|^[a-f0-9]{64}$")
_CVE_RE = re.compile(r"^CVE-\d{4}-\d{4,}$", re.IGNORECASE)
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")

SYNC_TYPE = "security.threat.sync"
RUN_STATUSES = ("requested", "running", "completed", "partial",
                "failed", "blocked", "cancelled")


# ── small helpers ─────────────────────────────────────────────────────────


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _clean_str(v: Any, limit: int = MAX_CTX_STRING) -> Optional[str]:
    """Strip control characters and truncate — feed text is untrusted."""
    if not isinstance(v, str):
        return None
    s = _CTRL_RE.sub("", v).strip()
    return s[:limit] if s else None


def _sanitize_context(obj: Any, depth: int = 0) -> Any:
    """JSON-safe, bounded copy of feed context. Never executes content."""
    if depth > 4:
        return None
    if isinstance(obj, dict):
        out = {}
        for i, (k, v) in enumerate(obj.items()):
            if i >= MAX_CTX_KEYS:
                break
            ks = _clean_str(str(k), 80)
            if ks is None:
                continue
            sv = _sanitize_context(v, depth + 1)
            if sv is not None:
                out[ks] = sv
        return out or None
    if isinstance(obj, (list, tuple)):
        return [_sanitize_context(v, depth + 1)
                for v in obj[:20]] or None
    if isinstance(obj, bool) or obj is None:
        return obj
    if isinstance(obj, (int, float)):
        return obj
    if isinstance(obj, str):
        return _clean_str(obj)
    return _clean_str(str(obj))


def _parse_dt(v: Any) -> Optional[datetime]:
    """Feed timestamps → aware datetime or None. Never raises."""
    if isinstance(v, datetime):
        return _aware(v)
    s = _clean_str(v, 60) if isinstance(v, str) else None
    if not s:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:26], fmt).replace(
                tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        return _aware(datetime.fromisoformat(s.replace("Z", "+00:00")))
    except ValueError:
        return None


# ── HTTP ──────────────────────────────────────────────────────────────────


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


def _http_get_text(url: str,
                   headers: Optional[dict] = None) -> str:
    """Bounded GET returning text. Raises on persistent failure."""
    last_exc: Optional[Exception] = None
    timeout = get_settings().threat_feed_timeout_seconds
    hdrs = {"User-Agent": USER_AGENT, **(headers or {})}
    for attempt in range(MAX_RETRIES + 1):
        try:
            with httpx.Client(timeout=timeout,
                              headers=hdrs) as c:
                r = c.get(url)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise httpx.HTTPStatusError(
                        f"feed HTTP {r.status_code}", request=r.request,
                        response=r)
                r.raise_for_status()
                return r.text[:MAX_RAW_BYTES * 10]
        except Exception as exc:  # noqa: BLE001 — retried below
            last_exc = exc
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_BACKOFF[min(attempt,
                                             len(RETRY_BACKOFF) - 1)])
    assert last_exc is not None
    raise last_exc


def _http_get_json(url: str,
                   headers: Optional[dict] = None) -> Any:
    return _json.loads(_http_get_text(url, headers=headers))


# ── indicator normalization ───────────────────────────────────────────────


def normalize_indicator(itype: str, raw: Any) -> Optional[str]:
    """Canonical indicator value, or None when unparseable/unsafe."""
    t = (itype or "").strip().lower()
    if t not in INDICATOR_TYPES:
        return None
    s = _clean_str(raw if isinstance(raw, str) else str(raw), 500)
    if not s:
        return None
    try:
        if t == "ip":
            return str(ipaddress.ip_address(s))
        if t == "domain":
            return disc.normalize_identifier("domain", s)
        if t == "url":
            return disc.normalize_identifier("url", s)
        if t == "hash":
            h = s.lower()
            return h if _HASH_RE.match(h) else None
        if t == "cve":
            m = _CVE_RE.match(s)
            return m.group(0).upper() if m else None
    except (ValueError, AttributeError):
        return None
    # "other" — sanitized free-form, still bounded
    return s[:200]


# ── feed adapters ─────────────────────────────────────────────────────────
#
# Each adapter returns (indicators, meta). An indicator dict:
#   {type, value, source_ref, confidence, context, published_at,
#    expires_at}
# Adapters are pure parsers over fetched text/JSON — they never touch
# the network themselves.


class FeedSkipped(Exception):
    """Feed cannot run in this configuration (e.g. missing API key) —
    recorded as a skip, not a failure."""


@dataclass
class FeedDef:
    id: str
    title: str
    description: str
    url: str
    parser: Callable[[Session, str], tuple[list[dict[str, Any]],
                                        dict[str, Any]]]
    cache_ttl: int
    indicator_types: tuple[str, ...]


def _parse_cisa_kev(session: Session, _body: str
                    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """CISA KEV catalog → cve indicators (uses vulnintel's cache)."""
    catalog = vulnintel.fetch_cisa_kev(session)
    out = []
    for cve_id, v in catalog.items():
        ctx = _sanitize_context({
            "vendor_project": v.get("vendorProject"),
            "product": v.get("product"),
            "known_ransomware": v.get("knownRansomwareCampaignUse"),
            "due_date": v.get("dueDate"),
            "notes": v.get("notes"),
        })
        out.append({
            "type": "cve", "value": str(cve_id),
            "source_ref": KEV_REF.format(cve=cve_id),
            "confidence": "high",
            "context": ctx,
            "published_at": _parse_dt(v.get("dateAdded")),
            "expires_at": None,
        })
    return out, {"entries": len(catalog)}


KEV_REF = "https://www.cisa.gov/known-exploited-vulnerabilities-catalog"


def _urlhaus_key() -> Optional[str]:
    key = get_settings().urlhaus_api_key
    return key.get_secret_value() if key else None


def _parse_urlhaus(session: Session, body: str
                   ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """URLhaus recent-URLs JSON → url indicators.

    abuse.ch requires an Auth-Key; when unset the feed is skipped
    honestly (caller records the skip, not a fabricated failure)."""
    key = _urlhaus_key()
    if not key:
        raise FeedSkipped("urlhaus requires UGA_URLHAUS_API_KEY")
    cached = _cache_get(session, "ti_urlhaus_raw", "recent",
                        CACHE_TTL_URLHAUS)
    data = cached if cached is not None else _http_get_json(
        URLHAUS_URL, headers={"Auth-Key": key})
    if cached is None:
        _cache_put(session, "ti_urlhaus_raw", "recent", data)
    urls = data.get("urls") if isinstance(data, dict) else None
    if not isinstance(urls, list):
        raise ValueError("malformed urlhaus payload")
    out = []
    for u in urls[:MAX_INDICATORS_PER_FEED]:
        if not isinstance(u, dict):
            continue
        out.append({
            "type": "url", "value": u.get("url"),
            "source_ref": f"https://urlhaus.abuse.ch/url/{u.get('id')}/",
            "confidence": "medium",
            "context": _sanitize_context({
                "threat": u.get("threat"),
                "url_status": u.get("url_status"),
                "tags": u.get("tags"),
                "reporter": u.get("reporter"),
            }),
            "published_at": _parse_dt(u.get("dateadded")),
            "expires_at": None,
        })
    return out, {"entries": len(out)}


def _parse_feodo(session: Session, body: str
                 ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Feodo Tracker IP blocklist CSV → ip indicators."""
    cached = _cache_get(session, "ti_feodo_raw", "ipblocklist",
                        CACHE_TTL_FEODO)
    text = cached if cached is not None else _http_get_text(FEODO_URL)
    if cached is None:
        _cache_put(session, "ti_feodo_raw", "ipblocklist", text)
    out = []
    skipped = 0
    reader = csv.reader(io.StringIO(text))
    header: Optional[list[str]] = None
    for row in reader:
        if not row or row[0].startswith("#"):
            continue
        cells = [c.strip().strip('"') for c in row]
        if header is None:
            # Current format has a header row; older dumps were bare IPs.
            if cells and cells[0].lower() == "first_seen_utc":
                header = [c.lower() for c in cells]
                continue
            header = []
        if len(cells) < 2 and header:
            skipped += 1
            continue
        if header:
            rec = dict(zip(header, cells))
            ip = rec.get("dst_ip") or ""
            port = rec.get("dst_port")
            ctx = _sanitize_context({k: rec[k] for k in
                                     ("malware", "c2_status")
                                     if rec.get(k)})
            if port:
                ctx["port"] = port
            published = rec.get("first_seen_utc") or None
        else:
            cell = cells[0] if cells else ""
            if ":" in cell:  # ip:port form
                ip, _, port = cell.partition(":")
            else:
                ip, port = cell, None
            ctx = _sanitize_context({"port": port} if port else {})
            published = None
        if not ip:
            skipped += 1
            continue
        out.append({
            "type": "ip", "value": ip,
            "source_ref": "https://feodotracker.abuse.ch/",
            "confidence": "medium",
            "context": ctx,
            "published_at": published,
            "expires_at": None,
        })
        if len(out) >= MAX_INDICATORS_PER_FEED:
            break
    return out, {"entries": len(out), "skipped": skipped}


def _parse_et_compromised(session: Session, body: str
                          ) -> tuple[list[dict[str, Any]],
                                     dict[str, Any]]:
    """ET Compromised IPs blocklist → ip indicators (one per line)."""
    cached = _cache_get(session, "ti_et_compromised", "ips",
                        CACHE_TTL_FEODO)
    text = cached if cached is not None else _http_get_text(
        ET_COMPROMISED_URL)
    if cached is None:
        _cache_put(session, "ti_et_compromised", "ips", text)
    out = []
    for line in text.splitlines():
        cell = line.strip()
        if not cell or cell.startswith("#"):
            continue
        out.append({
            "type": "ip", "value": cell,
            "source_ref": ET_COMPROMISED_URL,
            "confidence": "medium",
            "context": None,
            "published_at": None,
            "expires_at": None,
        })
        if len(out) >= MAX_INDICATORS_PER_FEED:
            break
    return out, {"entries": len(out)}


FEEDS: dict[str, FeedDef] = {
    FEED_CISA_KEV: FeedDef(
        id=FEED_CISA_KEV,
        title="CISA Known Exploited Vulnerabilities",
        description="US-CERT catalog of CVEs under active exploitation.",
        url=KEV_REF,
        parser=_parse_cisa_kev,
        cache_ttl=CACHE_TTL_URLHAUS,
        indicator_types=("cve",)),
    FEED_URLHAUS: FeedDef(
        id=FEED_URLHAUS,
        title="abuse.ch URLhaus",
        description="Recent malware-distribution URLs reported to "
                    "URLhaus.",
        url=URLHAUS_URL,
        parser=_parse_urlhaus,
        cache_ttl=CACHE_TTL_URLHAUS,
        indicator_types=("url",)),
    FEED_FEODO: FeedDef(
        id=FEED_FEODO,
        title="abuse.ch Feodo Tracker",
        description="IPs observed running botnet C2 / malware "
                    "infrastructure.",
        url=FEODO_URL,
        parser=_parse_feodo,
        cache_ttl=CACHE_TTL_FEODO,
        indicator_types=("ip",)),
    FEED_ET: FeedDef(
        id=FEED_ET,
        title="ET Compromised IPs",
        description="Emerging Threats blocklist of IPs observed "
                    "conducting malicious activity.",
        url=ET_COMPROMISED_URL,
        parser=_parse_et_compromised,
        cache_ttl=CACHE_TTL_FEODO,
        indicator_types=("ip",)),
}


def list_feeds() -> list[dict[str, Any]]:
    return [{"id": f.id, "title": f.title, "description": f.description,
             "url": f.url, "indicator_types": list(f.indicator_types),
             "cache_ttl_seconds": f.cache_ttl,
             "requires_key": f.id == FEED_URLHAUS and not _urlhaus_key()}
            for f in FEEDS.values()]


# ── sync orchestration ────────────────────────────────────────────────────


def request_threat_sync(
    session: Session, project_id: str, *,
    feeds: Optional[list[str]] = None,
    actor: str = "default",
) -> SecurityThreatSyncRun:
    """Create a threat-intelligence sync run.

    No authorization scope is required: ingestion fetches public feeds
    and correlation reads only already-authorized inventory — no
    authorized target is contacted. The project kill switch still
    applies, and every run is audit-logged.
    """
    dis = sec.security_disabled(session, project_id)
    if dis is not None:
        run = SecurityThreatSyncRun(
            id=str(uuid.uuid4()), project_id=project_id,
            feeds_json=feeds, status="blocked",
            error=f"security_disabled:{dis}", requested_by=actor,
            finished_at=_now())
        session.add(run)
        sec.record_audit(
            session, project_id, "threat_sync_blocked", actor,
            details={"run_id": run.id, "reason": run.error})
        session.flush()
        return run

    if feeds:
        bad = [f for f in feeds if f not in FEEDS]
        if bad:
            raise ConflictError(
                f"Unknown threat feeds: {', '.join(bad)}",
                code="unknown_feed")
    run = SecurityThreatSyncRun(
        id=str(uuid.uuid4()), project_id=project_id,
        feeds_json=feeds, status="requested", requested_by=actor)
    session.add(run)
    sec.record_audit(
        session, project_id, "threat_sync_requested", actor,
        details={"run_id": run.id, "feeds": feeds or "all"})
    session.flush()
    return run


def cancel_threat_sync(session: Session, run: SecurityThreatSyncRun,
                       actor: str) -> SecurityThreatSyncRun:
    if run.status in ("completed", "partial", "failed", "blocked",
                      "cancelled"):
        raise ConflictError(
            f"Cannot cancel sync in status '{run.status}'",
            code="invalid_sync_transition")
    run.cancel_requested_at = _now()
    run.cancel_requested_by = actor
    if run.status == "requested":
        run.status = "cancelled"
        run.finished_at = _now()
    session.flush()
    return run


def _cancelled(session: Session, run: SecurityThreatSyncRun) -> bool:
    # Read the flag with a targeted column query — session.expire(run)
    # would discard pending stats_json writes later in the run.
    return session.scalar(
        select(SecurityThreatSyncRun.cancel_requested_at)
        .where(SecurityThreatSyncRun.id == run.id)) is not None


# ── indicator upsert ──────────────────────────────────────────────────────


def _upsert_indicator(
    session: Session, project_id: str, feed: FeedDef,
    ind: dict[str, Any], stats: dict[str, Any],
) -> Optional[SecurityThreatIndicator]:
    """Insert or refresh a normalized indicator. Returns the row, or
    None when the value failed normalization (counted as dropped)."""
    value = normalize_indicator(ind.get("type"), ind.get("value"))
    if value is None:
        stats["parse_dropped"] += 1
        return None
    itype = (ind.get("type") or "").strip().lower()
    row = session.scalar(
        select(SecurityThreatIndicator).where(
            SecurityThreatIndicator.project_id == project_id,
            SecurityThreatIndicator.source == feed.id,
            SecurityThreatIndicator.indicator_type == itype,
            SecurityThreatIndicator.value == value))
    now = _now()
    published = _aware(_parse_dt(ind.get("published_at")))
    # expires_at is honored only when the feed supplies it — feed
    # entries do NOT age out by publication date (a KEV CVE added a
    # year ago is still exploited today). Staleness is tracked via
    # last_seen_at + per-source TTL in _expire_stale.
    expires = _aware(_parse_dt(ind.get("expires_at")))
    ctx = _sanitize_context(ind.get("context"))
    raw = _sanitize_context({
        "type": itype, "value": value,
        "source_ref": _clean_str(ind.get("source_ref"), 500),
        "context": ctx})
    if row is None:
        row = SecurityThreatIndicator(
            id=str(uuid.uuid4()), project_id=project_id,
            indicator_type=itype, value=value, source=feed.id,
            source_ref=_clean_str(ind.get("source_ref"), 500),
            confidence=(ind.get("confidence")
                        if ind.get("confidence") in CONFIDENCES
                        else "medium"),
            context_json=ctx, raw_json=raw,
            published_at=published, first_seen_at=now,
            last_seen_at=now, expires_at=expires, status="active")
        session.add(row)
        stats["indicators_new"] += 1
    else:
        row.last_seen_at = now
        row.status = "active"          # re-observed → revive
        if published and (row.published_at is None
                          or published < row.published_at):
            row.published_at = published
        row.expires_at = expires       # feed is authoritative
        if ctx:
            row.context_json = ctx
        stats["indicators_updated"] += 1
    session.flush()
    return row


def _expire_stale(session: Session, project_id: str,
                  source: str, stats: dict[str, Any]) -> None:
    """Mark indicators expired when past expires_at or not re-observed
    within the source TTL. Revoked stays revoked."""
    now = _now()
    ttl = timedelta(days=SOURCE_TTL_DAYS.get(source, 30))
    rows = session.scalars(
        select(SecurityThreatIndicator).where(
            SecurityThreatIndicator.project_id == project_id,
            SecurityThreatIndicator.source == source,
            SecurityThreatIndicator.status == "active")).all()
    for r in rows:
        last = _aware(r.last_seen_at) or now
        exp = _aware(r.expires_at)
        if (exp is not None and exp < now) or last < now - ttl:
            r.status = "expired"
            stats["indicators_expired"] += 1
    session.flush()


# ── correlation ───────────────────────────────────────────────────────────


def _dedup_key(ind: SecurityThreatIndicator, asset_id: Optional[str],
               finding_id: Optional[str], match_type: str) -> str:
    raw = (f"{ind.source}|{ind.indicator_type}|{ind.value}|"
           f"{asset_id or '-'}|{finding_id or '-'}|{match_type}")
    return hashlib.sha1(raw.encode()).hexdigest()[:32]


def _conf_cap(confidence: str, cap: str) -> str:
    order = {"high": 3, "medium": 2, "low": 1}
    return confidence if order.get(confidence, 2) <= order.get(cap, 2) \
        else cap


def _upsert_alert(
    session: Session, project_id: str, run: SecurityThreatSyncRun,
    ind: SecurityThreatIndicator, *, match_type: str,
    asset: Optional[SecurityInventoryAsset] = None,
    finding: Optional[SecurityFinding] = None,
    severity: str = "medium", confidence: Optional[str] = None,
    title: str = "", detail: Optional[str] = None,
    evidence: Optional[dict[str, Any]] = None,
    stats: Optional[dict[str, Any]] = None,
) -> SecurityThreatAlert:
    """Dedup on (project, dedup_key): refresh mutable fields, never
    resurrect a triaged status."""
    key = _dedup_key(ind, asset.id if asset else None,
                     finding.id if finding else None, match_type)
    alert = session.scalar(
        select(SecurityThreatAlert).where(
            SecurityThreatAlert.project_id == project_id,
            SecurityThreatAlert.dedup_key == key))
    conf = confidence or ind.confidence
    if match_type == "contextual":
        conf = _conf_cap(conf, "medium")
    elif match_type == "weak":
        conf = "low"
    sev = severity if severity in ALERT_SEVERITIES else "medium"
    if alert is None:
        alert = SecurityThreatAlert(
            id=str(uuid.uuid4()), project_id=project_id,
            indicator_id=ind.id,
            asset_id=asset.id if asset else None,
            finding_id=finding.id if finding else None,
            component_id=finding.component_id if finding else None,
            match_type=match_type, severity=sev, confidence=conf,
            status="open", title=title[:300], detail=detail,
            evidence_json=_sanitize_context(evidence),
            source=ind.source, run_id=run.id, dedup_key=key)
        session.add(alert)
        if stats is not None:
            stats["alerts_new"] += 1
    else:
        alert.run_id = run.id
        alert.severity = sev
        alert.confidence = conf
        alert.title = title[:300]
        alert.detail = detail
        alert.evidence_json = _sanitize_context(evidence)
        if stats is not None:
            stats["alerts_refreshed"] += 1
    session.flush()
    return alert


def _domain_related(a: str, b: str) -> bool:
    """True when one normalized domain is an ancestor of the other."""
    return a == b or a.endswith("." + b) or b.endswith("." + a)


def _ip_same_slash24(a: str, b: str) -> bool:
    try:
        ia, ib = ipaddress.ip_address(a), ipaddress.ip_address(b)
        if ia.version != 4 or ib.version != 4:
            return False
        return str(ipaddress.ip_network(f"{a}/24", strict=False)) == \
            str(ipaddress.ip_network(f"{b}/24", strict=False))
    except ValueError:
        return False


def correlate_threats(
    session: Session, project_id: str,
    run: SecurityThreatSyncRun,
) -> dict[str, Any]:
    """Correlate active indicators with inventory assets, software
    components and open vulnerability findings.

    Match taxonomy:
      direct     — indicator value equals an asset identifier, or a
                   finding's CVE id.
      contextual — related via evidence: URL host matches a domain
                   asset; domain ancestor/descendant; IP reached via a
                   ``resolves_to`` inventory relationship.
      weak       — same /24 as an asset IP, or indicator types that
                   cannot be tied to a specific asset (hash/other).

    Expired/revoked indicators auto-resolve their still-open alerts.
    """
    stats: dict[str, Any] = {"alerts_new": 0, "alerts_refreshed": 0,
                             "alerts_resolved": 0}
    now = _now()

    indicators = session.scalars(
        select(SecurityThreatIndicator).where(
            SecurityThreatIndicator.project_id == project_id,
            SecurityThreatIndicator.status == "active")).all()
    assets = session.scalars(
        select(SecurityInventoryAsset).where(
            SecurityInventoryAsset.project_id == project_id,
            SecurityInventoryAsset.state == "active")).all()
    findings = session.scalars(
        select(SecurityFinding).where(
            SecurityFinding.project_id == project_id,
            SecurityFinding.status == "open",
            SecurityFinding.state != "not_affected")).all()

    # indexes for correlation
    by_ident: dict[tuple[str, str], SecurityInventoryAsset] = {}
    by_domain: list[SecurityInventoryAsset] = []
    by_ip: list[SecurityInventoryAsset] = []
    for a in assets:
        by_ident[(a.asset_type, a.identifier)] = a
        if a.asset_type in ("domain", "subdomain", "hostname"):
            by_domain.append(a)
        elif a.asset_type == "ip":
            by_ip.append(a)

    # resolves_to edges: ip asset id → domain assets pointing at it
    ip_targets = {a.id for a in by_ip}
    if ip_targets:
        edges = session.scalars(
            select(SecurityAssetRelationship).where(
                SecurityAssetRelationship.project_id == project_id,
                SecurityAssetRelationship.relationship_type
                == "resolves_to",
                SecurityAssetRelationship.target_asset_id.in_(
                    ip_targets))).all()
        rel_domains: dict[str, list[SecurityInventoryAsset]] = {}
        asset_by_id = {a.id: a for a in assets}
        for e in edges:
            src = asset_by_id.get(e.source_asset_id)
            if src is not None:
                rel_domains.setdefault(e.target_asset_id, []).append(src)
    else:
        rel_domains = {}

    findings_by_cve: dict[str, list[SecurityFinding]] = {}
    for f in findings:
        findings_by_cve.setdefault((f.cve_id or "").upper(), []).append(f)

    open_alerts = session.scalars(
        select(SecurityThreatAlert).where(
            SecurityThreatAlert.project_id == project_id,
            SecurityThreatAlert.status.in_(("open", "acknowledged")))
        ).all()

    for ind in indicators:
        itype, val = ind.indicator_type, ind.value
        matched = False

        if itype == "cve":
            for f in findings_by_cve.get(val.upper(), []):
                matched = True
                asset = next((a for a in assets if a.id == f.asset_id),
                             None)
                _upsert_alert(
                    session, project_id, run, ind,
                    match_type="direct", asset=asset, finding=f,
                    severity=f.severity if f.severity in
                    ALERT_SEVERITIES else "high",
                    title=f"Exploited CVE {val} matches finding on "
                          f"{asset.identifier if asset else '?'}",
                    detail=(f"{val} is catalogued as known-exploited "
                            f"and matches an open {f.state} finding "
                            f"({f.vuln_id})."),
                    evidence={"cve": val, "finding_id": f.id,
                              "finding_state": f.state,
                              "source": ind.source},
                    stats=stats)
            # unmatched CVE indicators stay queryable, no alert —
            # a KEV entry alone is not project-relevant.
            continue

        # ip / domain / url indicators → asset correlation
        target_assets: list[tuple[SecurityInventoryAsset, str,
                                  Optional[dict[str, Any]]]] = []
        if itype == "ip":
            ip_asset = by_ident.get(("ip", val))
            if ip_asset is not None:
                target_assets.append((ip_asset, "direct", None))
                # domains resolving to this IP → contextual on them too
                for dom in rel_domains.get(ip_asset.id, []):
                    target_assets.append(
                        (dom, "contextual", {"via": "resolves_to"}))
            else:
                # weak: same /24 as an asset IP
                for a in by_ip:
                    if _ip_same_slash24(val, a.identifier):
                        target_assets.append(
                            (a, "weak", {"basis": "same_/24"}))
        elif itype in ("domain", "url"):
            probe = val
            if itype == "url":
                # normalized urls are "host[:port]/path" (no scheme)
                raw = val if "://" in val else f"https://{val}"
                probe = (urlparse(raw).hostname or "").lower()
            host = probe.rstrip(".")
            for a in by_domain:
                if a.identifier == host:
                    target_assets.append(
                        (a, "direct" if itype == "domain"
                         else "contextual",
                         {"matched_via": "host"}))
                elif _domain_related(a.identifier, host):
                    target_assets.append(
                        (a, "contextual",
                         {"matched_via": "domain_relation",
                          "indicator": val}))
            # url assets with identical normalized identifier
            if itype == "url":
                u = by_ident.get(("url", val))
                if u is not None and all(t[0].id != u.id
                                         for t in target_assets):
                    target_assets.append((u, "direct", None))
        elif itype in ("hash", "other"):
            # cannot be tied to a specific asset — weak project-level
            _upsert_alert(
                session, project_id, run, ind, match_type="weak",
                severity="low",
                title=f"Threat indicator ({itype}) from {ind.source} "
                      "has no asset attribution",
                detail="Indicator type cannot be correlated to a "
                       "specific authorized asset; retained for "
                       "awareness.",
                evidence={"indicator": val, "source": ind.source},
                stats=stats)
            matched = True

        for asset, mtype, extra in target_assets:
            matched = True
            ev = {"indicator": val, "source": ind.source,
                  "indicator_type": itype}
            if extra:
                ev.update(extra)
            _upsert_alert(
                session, project_id, run, ind, match_type=mtype,
                asset=asset, severity="medium",
                title=f"Threat indicator match: {itype} {val} → "
                      f"{asset.identifier}",
                detail=(f"{ind.source} reports {itype} indicator "
                        f"'{val}' matching authorized asset "
                        f"'{asset.identifier}' ({mtype} match). "
                        "This is an intelligence correlation, not "
                        "evidence of compromise."),
                evidence=ev, stats=stats)

        if not matched and itype in ("ip", "domain", "url"):
            # unmatched network indicators are stored but do not
            # generate alerts — feed volume would overwhelm triage.
            pass

    # auto-resolve open alerts whose indicator is no longer active
    active_ids = {i.id for i in indicators}
    for alert in open_alerts:
        if alert.indicator_id not in active_ids:
            ind_row = session.get(SecurityThreatIndicator,
                                  alert.indicator_id)
            if ind_row is not None and ind_row.status in (
                    "expired", "revoked"):
                alert.status = "resolved"
                alert.detail = ((alert.detail or "") +
                                " [auto-resolved: indicator expired]")
                stats["alerts_resolved"] += 1
    session.flush()
    return stats


# ── execution ─────────────────────────────────────────────────────────────


def execute_threat_sync(session: Session, run_id: str,
                        job_id: Optional[str] = None
                        ) -> dict[str, Any]:
    """Execute a threat-intelligence sync: ingest feeds, then
    correlate. Per-feed failures degrade to ``partial`` — one bad
    source never fabricates or blocks the others."""
    run = session.get(SecurityThreatSyncRun, run_id)
    if run is None:
        raise NotFoundError("Threat sync run not found")
    if run.status in ("completed", "partial", "failed", "blocked",
                      "cancelled"):
        return {"status": run.status, "reason": "already terminal"}

    dis = sec.security_disabled(session, run.project_id)
    if dis is not None:
        run.status = "blocked"
        run.error = f"security_disabled:{dis}"
        run.finished_at = _now()
        sec.record_audit(
            session, run.project_id, "threat_sync_blocked", "system",
            details={"run_id": run.id, "reason": run.error})
        return {"status": "blocked", "reason": run.error}

    run.status = "running"
    run.started_at = _now()
    if job_id:
        run.job_id = job_id
    session.flush()

    wanted = run.feeds_json or list(FEEDS.keys())
    stats: dict[str, Any] = {
        "feeds_total": 0, "feeds_ok": 0, "feeds_failed": 0,
        "feed_errors": {}, "indicators_new": 0,
        "indicators_updated": 0, "indicators_expired": 0,
        "parse_dropped": 0, "alerts_new": 0, "alerts_refreshed": 0,
        "alerts_resolved": 0, "current": None}

    for fid in wanted:
        feed = FEEDS.get(fid)
        if feed is None:
            continue
        if _cancelled(session, run):
            break
        stats["feeds_total"] += 1
        stats["current"] = f"ingest:{fid}"
        run.stats_json = dict(stats)
        session.flush()
        try:
            # adapters fetch via their own cache; pass empty body —
            # parsers that need HTTP ignore it and fetch internally.
            inds, meta = feed.parser(session, "")
            for ind in inds[:MAX_INDICATORS_PER_FEED]:
                _upsert_indicator(session, run.project_id, feed,
                                  ind, stats)
            _expire_stale(session, run.project_id, fid, stats)
            stats["feeds_ok"] += 1
            stats.setdefault("feed_meta", {})[fid] = meta
        except FeedSkipped as exc:
            stats.setdefault("feeds_skipped", {})[fid] = str(exc)[:200]
            logger.info("threat feed %s skipped: %s", fid, exc)
        except Exception as exc:  # noqa: BLE001 — honest per-feed failure
            stats["feeds_failed"] += 1
            stats["feed_errors"][fid] = f"{type(exc).__name__}: {exc}"[:200]
            logger.warning("threat feed %s failed: %s", fid, exc)
        session.flush()

    if not _cancelled(session, run):
        stats["current"] = "correlate"
        run.stats_json = dict(stats)
        session.flush()
        try:
            corr = correlate_threats(session, run.project_id, run)
            for k, v in corr.items():
                stats[k] = stats.get(k, 0) + v
        except Exception as exc:  # noqa: BLE001
            stats["correlation_error"] = f"{type(exc).__name__}: {exc}"[:200]
            logger.exception("threat correlation failed")

    stats["current"] = None
    run.stats_json = dict(stats)
    if _cancelled(session, run):
        run.status = "cancelled"
    else:
        run.status = ("partial" if stats["feeds_failed"]
                      or stats.get("correlation_error") else "completed")
    run.finished_at = _now()
    session.flush()
    sec.record_audit(
        session, run.project_id,
        "threat_sync_" + run.status, "system",
        details={"run_id": run.id, "stats": {
            k: v for k, v in stats.items() if k != "current"}})
    session.flush()
    return {"status": run.status, "stats": stats}


def set_alert_status(
    session: Session, alert: SecurityThreatAlert, *,
    status: str, suppression_reason: Optional[str] = None,
    actor: str = "system",
) -> SecurityThreatAlert:
    """Triage an alert. Suppression/false-positive require a reason;
    acknowledged records who accepted it."""
    if status not in ALERT_STATUSES:
        raise ConflictError(f"Invalid alert status '{status}'",
                            code="invalid_alert_status")
    if status in ("suppressed", "false_positive") and not (
            suppression_reason or "").strip():
        raise ConflictError(
            "suppression_reason is required for suppressed/"
            "false_positive", code="reason_required")
    alert.status = status
    if status == "acknowledged":
        alert.acknowledged_by = actor
        alert.acknowledged_at = _now()
    if suppression_reason is not None:
        alert.suppression_reason = suppression_reason.strip()[:2000]
    session.flush()
    return alert


# ── attack-surface analysis ───────────────────────────────────────────────

_EXPOSED_TYPES = {"domain", "subdomain", "hostname", "url", "service",
                  "api", "cloud_endpoint"}
_CERT_WARN_DAYS = 30


def exposure_analysis(session: Session, project_id: str) -> dict[str, Any]:
    """Defensive attack-surface summary over authorized inventory.

    Aggregates externally-exposed assets, vulnerable components,
    certificate expiry pressure, open configuration weaknesses and
    correlated threat intelligence. Read-only — no target contact.
    """
    assets = session.scalars(
        select(SecurityInventoryAsset).where(
            SecurityInventoryAsset.project_id == project_id,
            SecurityInventoryAsset.state == "active")).all()
    exposed = [a for a in assets if a.asset_type in _EXPOSED_TYPES]

    findings = session.scalars(
        select(SecurityFinding).where(
            SecurityFinding.project_id == project_id,
            SecurityFinding.status == "open",
            SecurityFinding.state != "not_affected")).all()
    by_sev: dict[str, int] = {}
    for f in findings:
        by_sev[f.severity] = by_sev.get(f.severity, 0) + 1

    components = session.scalars(
        select(SecuritySoftwareComponent).where(
            SecuritySoftwareComponent.project_id == project_id)
        ).all()

    config_findings = session.scalars(
        select(SecurityConfigFinding).where(
            SecurityConfigFinding.project_id == project_id,
            SecurityConfigFinding.status == "open")).all()
    config_bad = [f for f in config_findings
                  if f.result in ("failed", "warning")]
    cfg_by_sev: dict[str, int] = {}
    for f in config_bad:
        cfg_by_sev[f.severity] = cfg_by_sev.get(f.severity, 0) + 1

    # certificate expiry pressure from tls.certificate findings
    expiring: list[dict[str, Any]] = []
    for f in config_findings:
        if f.check_id != "tls.certificate" or f.result == "passed":
            continue
        ev = f.evidence_json or {}
        days = ev.get("days_until_expiry")
        if isinstance(days, (int, float)) and days <= _CERT_WARN_DAYS:
            expiring.append({
                "asset_id": f.asset_id, "check_id": f.check_id,
                "result": f.result, "days_until_expiry": days,
                "detail": f.detail})

    indicators = session.scalar(
        select(func.count()).select_from(SecurityThreatIndicator)
        .where(SecurityThreatIndicator.project_id == project_id,
               SecurityThreatIndicator.status == "active")) or 0
    ind_by_type = {r[0]: r[1] for r in session.execute(
        select(SecurityThreatIndicator.indicator_type,
               func.count())
        .where(SecurityThreatIndicator.project_id == project_id,
               SecurityThreatIndicator.status == "active")
        .group_by(SecurityThreatIndicator.indicator_type)
    ).all()}

    alerts = session.scalars(
        select(SecurityThreatAlert).where(
            SecurityThreatAlert.project_id == project_id,
            SecurityThreatAlert.status == "open")).all()
    alert_by_match = {"direct": 0, "contextual": 0, "weak": 0}
    alert_by_sev: dict[str, int] = {}
    for a in alerts:
        alert_by_match[a.match_type] = \
            alert_by_match.get(a.match_type, 0) + 1
        alert_by_sev[a.severity] = alert_by_sev.get(a.severity, 0) + 1

    # per-asset exposure rows (top 50 by worst vulnerability severity)
    asset_ids = {a.id for a in exposed}
    sev_rank = {"critical": 4, "high": 3, "medium": 2, "low": 1,
                "none": 0, "unknown": -1, "info": 0}
    per_asset: dict[str, dict[str, Any]] = {}
    for f in findings:
        if f.asset_id not in asset_ids:
            continue
        row = per_asset.setdefault(f.asset_id, {
            "vuln_findings": 0, "worst_severity": "info"})
        row["vuln_findings"] += 1
        if sev_rank.get(f.severity, -1) > sev_rank.get(
                row["worst_severity"], -1):
            row["worst_severity"] = f.severity

    asset_by_id = {a.id: a for a in assets}
    exposure_rows = []
    for aid, row in sorted(
            per_asset.items(),
            key=lambda kv: -sev_rank.get(kv[1]["worst_severity"], -1)
            )[:50]:
        a = asset_by_id.get(aid)
        if a is None:
            continue
        cfg_open = sum(1 for f in config_bad if f.asset_id == aid)
        cert_days = [e["days_until_expiry"] for e in expiring
                     if e["asset_id"] == aid]
        alert_n = sum(1 for al in alerts if al.asset_id == aid)
        exposure_rows.append({
            "asset_id": aid, "identifier": a.identifier,
            "asset_type": a.asset_type,
            "vuln_findings": row["vuln_findings"],
            "worst_vuln_severity": row["worst_severity"],
            "open_config_issues": cfg_open,
            "min_cert_days": min(cert_days) if cert_days else None,
            "open_threat_alerts": alert_n,
        })

    return {
        "project_id": project_id,
        "generated_at": _now().isoformat(),
        "totals": {
            "active_assets": len(assets),
            "exposed_assets": len(exposed),
            "software_components": len(components),
            "open_vuln_findings": len(findings),
            "open_config_issues": len(config_bad),
            "expiring_certificates": len(expiring),
            "active_indicators": indicators,
            "open_threat_alerts": len(alerts),
        },
        "vuln_findings_by_severity": by_sev,
        "config_issues_by_severity": cfg_by_sev,
        "indicators_by_type": ind_by_type,
        "alerts_by_match_type": alert_by_match,
        "alerts_by_severity": alert_by_sev,
        "expiring_certificates": expiring[:50],
        "asset_exposure": exposure_rows,
    }

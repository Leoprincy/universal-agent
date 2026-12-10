"""Stage 14.2: authorized asset discovery & inventory.

Builds on the Stage 14.1 enforcement layer — every discovery method maps
to an assessment type and goes through ``sec.request_assessment`` /
``sec.evaluate_assessment``, so scope status, target authorization,
rate limits, concurrency limits, kill switches and the audit trail all
apply unchanged.

Discovery methods (all bounded — hard caps on targets, results and
per-request timeouts; no internet-wide scanning):

- ``user_list``        — import user-provided asset identifiers.
- ``dns_records``      — passive DNS via DNS-over-HTTPS (A/AAAA/MX/NS/
  CNAME/TXT). No new dependencies.
- ``certificate_transparency`` — public CT logs via crt.sh.
- ``domain_metadata``  — RDAP domain records.
- ``web_metadata``     — ONE bounded HTTP GET per authorized target to
  read title/server/generator headers (active-limited; requires the
  scope to permit the ``web_metadata`` assessment type).

Dedup: (project_id, asset_type, identifier) is unique; repeat runs update
``last_seen_at``/``miss_count`` and never create duplicates. Assets that
disappear are never deleted — ``miss_count``/``state`` and append-only
``SecurityAssetEvent`` rows track the change honestly.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlparse

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.database.models import (
    Project,
    SecurityAssessment,
    SecurityAssetEvent,
    SecurityAssetRelationship,
    SecurityAuthorizationScope,
    SecurityDiscoveryRun,
    SecurityInventoryAsset,
)
from app.security import service as sec

logger = logging.getLogger(__name__)

# method name -> assessment_type enforced through Stage 14.1 scopes
METHOD_ASSESSMENT_TYPES = {
    "user_list": "asset_import",
    "dns_records": "dns_discovery",
    "certificate_transparency": "ct_discovery",
    "domain_metadata": "domain_metadata",
    "web_metadata": "web_metadata",
}
METHODS = tuple(METHOD_ASSESSMENT_TYPES)

MAX_TARGETS_PER_RUN = 10
MAX_CT_ENTRIES = 500
MAX_DNS_ANSWERS_PER_TYPE = 20
HTTP_TIMEOUT = 10.0
USER_AGENT = "UGA-AuthorizedDiscovery/14.2 (+local-first)"
INACTIVE_AFTER_MISSES = 2

_ASSET_TYPES = {
    "domain", "subdomain", "hostname", "ip", "ip_range", "url",
    "service", "certificate", "technology", "cloud_endpoint", "api",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ── identifier normalization ──────────────────────────────────────────────


def normalize_identifier(asset_type: str, raw: str) -> Optional[str]:
    """Canonical dedup identifier, or None when unparseable."""
    t = asset_type.strip().lower()
    v = (raw or "").strip()
    if not v:
        return None
    try:
        if t == "ip":
            return str(ipaddress.ip_address(v))
        if t == "ip_range":
            return str(ipaddress.ip_network(v, strict=False))
    except ValueError:
        return None
    if t == "url":
        p = urlparse(v if "://" in v else f"https://{v}")
        host = (p.hostname or "").lower().rstrip(".")
        if not host:
            return None
        port = f":{p.port}" if p.port and p.port not in (80, 443) else ""
        path = p.path.rstrip("/") or "/"
        return f"{host}{port}{path}"
    # domain-ish types share host normalization
    host = v.lower()
    if "://" in host:
        host = (urlparse(host).hostname or "").lower()
    host = host.split("/")[0].split(":")[0].rstrip(".")
    return host or None


def classify_identifier(raw: str) -> tuple[str, str]:
    """Best-effort (asset_type, identifier) for a bare string."""
    v = raw.strip()
    try:
        ipaddress.ip_address(v)
        return "ip", str(ipaddress.ip_address(v))
    except ValueError:
        pass
    if "/" in v:
        try:
            return "ip_range", str(ipaddress.ip_network(v, strict=False))
        except ValueError:
            pass
    if "://" in v:
        return "url", normalize_identifier("url", v) or v.lower()
    host = v.lower().rstrip(".")
    n = sec.normalize_target(host)
    if n["kind"] == "ip":
        return "ip", n["value"]
    if n["kind"] == "ip_range":
        return "ip_range", n["value"]
    # subdomain if it has >=2 dots and isn't a bare public suffix guess
    parts = host.split(".")
    if len(parts) >= 3:
        return "subdomain", host
    return "domain", host


def identifier_in_scope(
    session: Session, project_id: str,
    scope: SecurityAuthorizationScope, raw: str,
) -> bool:
    """True when ``raw`` matches one of the scope's authorized targets."""
    n = sec.normalize_target(raw)
    return any(
        sec._target_matches(n, st, session, project_id)
        for st in scope.authorized_targets_json or [])


# ── inventory upserts ─────────────────────────────────────────────────────


def _asset_event(
    session: Session, project_id: str, asset_id: str,
    event_type: str, *, run_id: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
) -> SecurityAssetEvent:
    ev = SecurityAssetEvent(
        id=str(uuid.uuid4()), project_id=project_id, asset_id=asset_id,
        run_id=run_id, event_type=event_type, details_json=details)
    session.add(ev)
    return ev


def upsert_asset(
    session: Session, project_id: str, *,
    asset_type: str, identifier: str,
    scope_id: Optional[str] = None,
    parent_asset_id: Optional[str] = None,
    source: str = "manual",
    verification_state: str = "unverified",
    risk_state: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
    in_scope: bool = True,
    run_id: Optional[str] = None,
    actor: str = "system",
) -> tuple[SecurityInventoryAsset, bool]:
    """Insert or refresh an inventory asset. Returns (asset, created).

    Never deletes; repeat sightings reset ``miss_count`` and reactivate
    inactive assets with an event. Scope adoption: an unscoped asset
    observed under an authorized scope gains ``scope_id``; out-of-scope
    sightings never strip an existing scope link.
    """
    asset_type = asset_type.strip().lower()
    if asset_type not in _ASSET_TYPES:
        raise ConflictError(f"Unknown inventory asset type '{asset_type}'",
                            code="invalid_asset_type")
    ident = normalize_identifier(asset_type, identifier)
    if not ident:
        raise ConflictError(f"Cannot normalize identifier '{identifier}'",
                            code="invalid_identifier")

    asset = session.scalar(
        select(SecurityInventoryAsset).where(
            SecurityInventoryAsset.project_id == project_id,
            SecurityInventoryAsset.asset_type == asset_type,
            SecurityInventoryAsset.identifier == ident))
    now = _now()
    created = asset is None
    if created:
        asset = SecurityInventoryAsset(
            id=str(uuid.uuid4()), project_id=project_id,
            scope_id=scope_id if in_scope else None,
            asset_type=asset_type, identifier=ident,
            parent_asset_id=parent_asset_id,
            discovery_source=source,
            verification_state=verification_state,
            risk_state=risk_state or "unknown",
            metadata_json=metadata or {},
            first_seen_at=now, last_seen_at=now,
            created_by=actor)
        session.add(asset)
        session.flush()
        _asset_event(session, project_id, asset.id, "discovered",
                     run_id=run_id,
                     details={"asset_type": asset_type,
                              "identifier": ident, "source": source,
                              "in_scope": in_scope})
        return asset, True

    # existing — refresh observation fields
    if in_scope and scope_id and asset.scope_id is None:
        asset.scope_id = scope_id
    if parent_asset_id and asset.parent_asset_id is None:
        asset.parent_asset_id = parent_asset_id
    if metadata:
        merged = dict(asset.metadata_json or {})
        merged.update(metadata)
        asset.metadata_json = merged
    if in_scope:
        merged = dict(asset.metadata_json or {})
        merged["out_of_scope"] = False
        asset.metadata_json = merged
    else:
        merged = dict(asset.metadata_json or {})
        merged["out_of_scope"] = True
        asset.metadata_json = merged
    was_inactive = asset.state == "inactive"
    asset.last_seen_at = now
    if asset.miss_count:
        asset.miss_count = 0
    if was_inactive:
        asset.state = "active"
        _asset_event(session, project_id, asset.id, "reactivated",
                     run_id=run_id, details={"source": source})
    if verification_state != "unverified" or asset.verification_state == "unverified":
        # prefer stronger states; never downgrade verified -> unverified
        order = {"unverified": 0, "invalid": 1, "verified": 2}
        if order.get(verification_state, 0) >= order.get(
                asset.verification_state, 0):
            asset.verification_state = verification_state
    if risk_state:
        asset.risk_state = risk_state
    asset.updated_at = now
    session.flush()
    return asset, False


def add_relationship(
    session: Session, project_id: str, *,
    source_asset_id: str, target_asset_id: str,
    relationship_type: str, source: str = "manual",
    evidence: Optional[dict[str, Any]] = None,
    run_id: Optional[str] = None,
) -> SecurityAssetRelationship:
    """Insert-or-refresh an evidence-backed relationship (deduped)."""
    rel = session.scalar(
        select(SecurityAssetRelationship).where(
            SecurityAssetRelationship.project_id == project_id,
            SecurityAssetRelationship.source_asset_id == source_asset_id,
            SecurityAssetRelationship.target_asset_id == target_asset_id,
            SecurityAssetRelationship.relationship_type == relationship_type,
            SecurityAssetRelationship.discovery_source == source))
    now = _now()
    if rel is None:
        rel = SecurityAssetRelationship(
            id=str(uuid.uuid4()), project_id=project_id,
            source_asset_id=source_asset_id,
            target_asset_id=target_asset_id,
            relationship_type=relationship_type,
            evidence_json=evidence, discovery_source=source,
            first_seen_at=now, last_seen_at=now)
        session.add(rel)
        session.flush()
        for aid in (source_asset_id, target_asset_id):
            _asset_event(session, project_id, aid, "relationship_added",
                         run_id=run_id,
                         details={"relationship": relationship_type,
                                  "peer": source_asset_id
                                  if aid == target_asset_id
                                  else target_asset_id,
                                  "evidence": evidence})
        return rel
    rel.last_seen_at = now
    if evidence:
        merged = dict(rel.evidence_json or {})
        merged.update(evidence)
        rel.evidence_json = merged
    session.flush()
    return rel


# ── run lifecycle ─────────────────────────────────────────────────────────


def request_discovery(
    session: Session, project_id: str, *,
    scope_id: str, methods: list[str],
    targets: Optional[list[str]] = None,
    actor: str = "default",
) -> SecurityDiscoveryRun:
    """Create a discovery run. Every requested method is evaluated through
    the Stage 14.1 policy engine; blocked methods are recorded, allowed
    ones produce SecurityAssessment rows that rate/concurrency limits
    count. If every method is blocked the run is ``blocked``."""
    scope = session.get(SecurityAuthorizationScope, scope_id)
    if scope is None or scope.project_id != project_id:
        raise NotFoundError("Authorization scope not found")

    methods = [m.strip().lower() for m in methods]
    unknown = [m for m in methods if m not in METHOD_ASSESSMENT_TYPES]
    if unknown:
        raise ConflictError(
            f"Unknown discovery methods: {unknown}. "
            f"Available: {sorted(METHODS)}", code="invalid_method")
    if not methods:
        raise ConflictError("At least one discovery method is required",
                            code="empty_methods")

    # resolve effective targets: explicit subset must itself be in scope
    scope_targets = [
        str(t.get("value")) for t in scope.authorized_targets_json or []
        if isinstance(t, dict) and t.get("value")]
    eff_targets = targets or scope_targets
    if not eff_targets:
        raise ConflictError("Scope has no authorized targets to discover",
                            code="empty_targets")
    if len(eff_targets) > MAX_TARGETS_PER_RUN:
        raise ConflictError(
            f"At most {MAX_TARGETS_PER_RUN} targets per discovery run",
            code="too_many_targets")

    run = SecurityDiscoveryRun(
        id=str(uuid.uuid4()), project_id=project_id, scope_id=scope_id,
        methods_json=methods, targets_json=eff_targets,
        status="requested", requested_by=actor)
    session.add(run)
    session.flush()

    # Per-method request-time evaluation (pure — no rows) decides which
    # methods are currently permitted; the run itself is persisted as ONE
    # SecurityAssessment of type ``security_discovery`` so rate and
    # concurrency limits count runs, not methods.
    method_decisions: dict[str, dict[str, Any]] = {}
    for method in methods:
        decision = sec.evaluate_assessment(
            session, project_id, scope_id=scope_id,
            assessment_type=METHOD_ASSESSMENT_TYPES[method],
            targets=eff_targets, actor=actor)
        method_decisions[method] = {
            "allowed": decision["allowed"],
            "reason": decision["reason"]}

    assessment, run_decision = sec.request_assessment(
        session, project_id, scope_id=scope_id,
        assessment_type="security_discovery", targets=eff_targets,
        actor=actor, notes=(
            f"discovery run {methods} -> {eff_targets}"))
    any_method_allowed = any(d["allowed"] for d in method_decisions.values())
    run.assessment_ids_json = {
        "assessment_id": assessment.id,
        "method_decisions": method_decisions,
    }
    run.status = ("authorized" if run_decision["allowed"]
                  and any_method_allowed else "blocked")
    if run.status == "blocked":
        run.error = ("discovery not permitted"
                     if not run_decision["allowed"]
                     else "all discovery methods blocked by policy")
        assessment.status = "blocked"
        assessment.finished_at = _now()
        run.finished_at = _now()
    sec.record_audit(
        session, project_id, "discovery_requested", actor,
        scope_id=scope_id, details={
            "run_id": run.id, "methods": methods,
            "targets": eff_targets, "status": run.status})
    session.flush()
    return run


def cancel_discovery(
    session: Session, run: SecurityDiscoveryRun, actor: str,
) -> SecurityDiscoveryRun:
    if run.status in ("completed", "partial", "failed", "blocked",
                      "cancelled"):
        raise ConflictError(
            f"Cannot cancel discovery run in status '{run.status}'",
            code="invalid_discovery_transition")
    run.cancel_requested_at = _now()
    run.cancel_requested_by = actor
    if run.status == "requested":
        run.status = "cancelled"
        run.finished_at = _now()
    session.flush()
    return run


# ── passive collectors (bounded) ──────────────────────────────────────────


def _doh_query(name: str, qtype: str) -> list[dict[str, Any]]:
    """DNS-over-HTTPS via dns.google — returns Answer dicts."""
    url = f"https://dns.google/resolve?name={name}&type={qtype}"
    with httpx.Client(timeout=HTTP_TIMEOUT,
                      headers={"User-Agent": USER_AGENT}) as client:
        r = client.get(url)
        r.raise_for_status()
        data = r.json()
    return data.get("Answer") or []


_DNS_NAME_RE = re.compile(
    r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}\.?$")


def _looks_like_dns_name(name: str) -> bool:
    return bool(_DNS_NAME_RE.match(name))


def _crtsh_names(domain: str) -> list[str]:
    url = f"https://crt.sh/?q=%25.{domain}&output=json"
    with httpx.Client(timeout=HTTP_TIMEOUT,
                      headers={"User-Agent": USER_AGENT}) as client:
        r = client.get(url)
        r.raise_for_status()
        entries = r.json()
    names: list[str] = []
    for e in entries[:MAX_CT_ENTRIES]:
        for n in str(e.get("name_value") or "").split("\n"):
            n = n.strip().lower().lstrip("*.").rstrip(".")
            if n and _looks_like_dns_name(n):
                names.append(n)
    return sorted(set(names))


def _rdap_domain(domain: str) -> Optional[dict[str, Any]]:
    url = f"https://rdap.org/domain/{domain}"
    with httpx.Client(timeout=HTTP_TIMEOUT,
                      headers={"User-Agent": USER_AGENT}) as client:
        r = client.get(url)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()


def _web_meta(target: str) -> Optional[dict[str, Any]]:
    """Single bounded GET — title, server, generator, powered-by."""
    url = target if "://" in target else f"https://{target}"
    with httpx.Client(timeout=HTTP_TIMEOUT, follow_redirects=True,
                      headers={"User-Agent": USER_AGENT}) as client:
        r = client.get(url)
    text = r.text[:200_000]
    title = None
    m = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
    if m:
        title = re.sub(r"\s+", " ", m.group(1)).strip()[:200]
    gen = None
    m = re.search(
        r'<meta[^>]+name=["\']generator["\'][^>]+content=["\']([^"\']+)',
        text, re.I)
    if m:
        gen = m.group(1).strip()[:100]
    techs = []
    for hdr, tech in (("server", None), ("x-powered-by", None)):
        v = r.headers.get(hdr)
        if v:
            techs.append(f"{hdr}:{v.strip()[:80]}")
    if gen:
        techs.append(f"generator:{gen}")
    return {
        "status_code": r.status_code, "final_url": str(r.url),
        "title": title, "technologies": techs,
    }


# ── method executors ──────────────────────────────────────────────────────


def _domain_targets(targets: list[str]) -> list[str]:
    """Keep only domain/hostname/subdomain/url targets for DNS/CT/RDAP."""
    out = []
    for t in targets:
        n = sec.normalize_target(t)
        if n["kind"] in ("domain", "hostname"):
            out.append(n["value"])
        elif n["kind"] == "ip" or n["kind"] == "ip_range":
            continue
    return sorted(set(out))


def _upsert_rel_safe(session, project_id, **kw):
    try:
        return add_relationship(session, project_id, **kw)
    except Exception:
        session.flush()
        raise


def run_user_list(
    session: Session, run: SecurityDiscoveryRun, scope,
    items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Import caller-supplied asset declarations (payload assets_json)."""
    stats = {"imported": 0, "duplicates": 0, "rejected": 0}
    for item in items[:200]:
        atype = str(item.get("type") or "").lower()
        ident = str(item.get("identifier") or item.get("value") or "")
        if atype not in _ASSET_TYPES or not ident:
            stats["rejected"] += 1
            continue
        in_scope = identifier_in_scope(session, run.project_id, scope, ident)
        asset, created = upsert_asset(
            session, run.project_id, asset_type=atype, identifier=ident,
            scope_id=run.scope_id, source="user_provided",
            verification_state=str(item.get("verification_state")
                                   or "unverified"),
            risk_state=item.get("risk_state"),
            metadata=item.get("metadata"),
            in_scope=in_scope, run_id=run.id, actor=run.requested_by)
        stats["imported" if created else "duplicates"] += 1
    return stats


def run_dns_records(
    session: Session, run: SecurityDiscoveryRun, scope,
) -> dict[str, Any]:
    stats = {"queries": 0, "answers": 0, "errors": 0,
             "assets_created": 0, "relationships": 0}
    targets = _domain_targets(run.targets_json or [])
    seen_assets: set[str] = set()
    for domain in targets:
        domain_asset, _ = upsert_asset(
            session, run.project_id, asset_type="domain",
            identifier=domain, scope_id=run.scope_id,
            source="dns_records",
            verification_state="verified",
            in_scope=identifier_in_scope(
                session, run.project_id, scope, domain),
            run_id=run.id, actor=run.requested_by)
        seen_assets.add(domain_asset.id)
        for qtype in ("A", "AAAA", "MX", "NS", "CNAME", "TXT"):
            try:
                answers = _doh_query(domain, qtype)
            except Exception as exc:
                stats["errors"] += 1
                logger.info("DoH %s %s failed: %s", qtype, domain, exc)
                continue
            stats["queries"] += 1
            for ans in answers[:MAX_DNS_ANSWERS_PER_TYPE]:
                stats["answers"] += 1
                rtype = str(ans.get("type") or "")
                data = str(ans.get("data") or "").strip().rstrip(".")
                if not data:
                    continue
                evidence = {"record_type": qtype, "answer": data,
                            "ttl": ans.get("TTL"), "run_id": run.id}
                if qtype in ("A", "AAAA"):
                    try:
                        canon = str(ipaddress.ip_address(data))
                    except ValueError:
                        continue
                    tgt, created = upsert_asset(
                        session, run.project_id, asset_type="ip",
                        identifier=canon, scope_id=run.scope_id,
                        source="dns_records", verification_state="verified",
                        in_scope=identifier_in_scope(
                            session, run.project_id, scope, canon),
                        run_id=run.id, actor=run.requested_by)
                    stats["assets_created"] += int(created)
                    seen_assets.add(tgt.id)
                    add_relationship(
                        session, run.project_id,
                        source_asset_id=domain_asset.id,
                        target_asset_id=tgt.id,
                        relationship_type="resolves_to",
                        source="dns_records", evidence=evidence,
                        run_id=run.id)
                    stats["relationships"] += 1
                elif qtype in ("MX", "NS", "CNAME"):
                    # delegate target is a hostname — may be out of scope
                    host = data.lower()
                    tgt, created = upsert_asset(
                        session, run.project_id,
                        asset_type="subdomain" if host.count(".") >= 2
                        else "domain",
                        identifier=host, scope_id=run.scope_id,
                        source="dns_records", verification_state="verified",
                        in_scope=identifier_in_scope(
                            session, run.project_id, scope, host),
                        run_id=run.id, actor=run.requested_by)
                    stats["assets_created"] += int(created)
                    rel_type = {"MX": "delegates_to", "NS": "delegates_to",
                                "CNAME": "delegates_to"}[qtype]
                    add_relationship(
                        session, run.project_id,
                        source_asset_id=domain_asset.id,
                        target_asset_id=tgt.id,
                        relationship_type=rel_type, source="dns_records",
                        evidence=evidence, run_id=run.id)
                    stats["relationships"] += 1
                elif qtype == "TXT":
                    meta = dict(domain_asset.metadata_json or {})
                    txts = list(meta.get("txt_records") or [])
                    if data not in txts:
                        txts.append(data[:300])
                    meta["txt_records"] = txts[:20]
                    domain_asset.metadata_json = meta
    return stats


def run_certificate_transparency(
    session: Session, run: SecurityDiscoveryRun, scope,
) -> dict[str, Any]:
    stats = {"queries": 0, "names": 0, "errors": 0,
             "assets_created": 0, "relationships": 0}
    targets = _domain_targets(run.targets_json or [])
    for domain in targets:
        try:
            names = _crtsh_names(domain)
        except Exception as exc:
            stats["errors"] += 1
            logger.info("crt.sh %s failed: %s", domain, exc)
            continue
        stats["queries"] += 1
        stats["names"] += len(names)
        # parent domain asset
        parent, _ = upsert_asset(
            session, run.project_id, asset_type="domain",
            identifier=domain, scope_id=run.scope_id,
            source="certificate_transparency",
            in_scope=identifier_in_scope(
                session, run.project_id, scope, domain),
            run_id=run.id, actor=run.requested_by)
        for name in names[:MAX_CT_ENTRIES]:
            in_scope = identifier_in_scope(
                session, run.project_id, scope, name)
            atype = ("subdomain" if name != domain
                     and name.endswith("." + domain) else "domain")
            child, created = upsert_asset(
                session, run.project_id, asset_type=atype,
                identifier=name, scope_id=run.scope_id,
                parent_asset_id=parent.id if atype == "subdomain"
                else None,
                source="certificate_transparency",
                verification_state="unverified",
                in_scope=in_scope, run_id=run.id,
                actor=run.requested_by)
            stats["assets_created"] += int(created)
            if atype == "subdomain":
                add_relationship(
                    session, run.project_id,
                    source_asset_id=parent.id, target_asset_id=child.id,
                    relationship_type="parent_of",
                    source="certificate_transparency",
                    evidence={"via": "ct_log_name", "run_id": run.id},
                    run_id=run.id)
                stats["relationships"] += 1
    return stats


def run_domain_metadata(
    session: Session, run: SecurityDiscoveryRun, scope,
) -> dict[str, Any]:
    stats = {"queries": 0, "found": 0, "errors": 0}
    for domain in _domain_targets(run.targets_json or []):
        try:
            rdap = _rdap_domain(domain)
        except Exception as exc:
            stats["errors"] += 1
            logger.info("RDAP %s failed: %s", domain, exc)
            continue
        stats["queries"] += 1
        if not rdap:
            continue
        stats["found"] += 1
        asset, _ = upsert_asset(
            session, run.project_id, asset_type="domain",
            identifier=domain, scope_id=run.scope_id,
            source="domain_metadata", verification_state="verified",
            in_scope=identifier_in_scope(
                session, run.project_id, scope, domain),
            run_id=run.id, actor=run.requested_by)
        meta = dict(asset.metadata_json or {})
        meta["rdap"] = {
            "ldhName": rdap.get("ldhName"),
            "status": rdap.get("status"),
            "events": rdap.get("events"),
            "entities": [
                {"handle": e.get("handle"),
                 "roles": e.get("roles"),
                 "vcard_array": e.get("vcardArray")}
                for e in (rdap.get("entities") or [])[:5]],
        }
        asset.metadata_json = meta
        session.flush()
    return stats


def run_web_metadata(
    session: Session, run: SecurityDiscoveryRun, scope,
) -> dict[str, Any]:
    stats = {"fetches": 0, "ok": 0, "errors": 0,
             "assets_created": 0, "relationships": 0}
    for target in (run.targets_json or [])[:MAX_TARGETS_PER_RUN]:
        n = sec.normalize_target(target)
        if n["kind"] not in ("domain", "hostname"):
            continue  # web metadata only for name-based targets
        try:
            meta = _web_meta(n["value"])
        except Exception as exc:
            stats["errors"] += 1
            logger.info("web meta %s failed: %s", target, exc)
            continue
        stats["fetches"] += 1
        if not meta:
            continue
        if 200 <= int(meta.get("status_code") or 0) < 400:
            stats["ok"] += 1
        host = (urlparse(meta["final_url"]).hostname or n["value"]).lower()
        url_asset, created = upsert_asset(
            session, run.project_id, asset_type="url",
            identifier=meta["final_url"], scope_id=run.scope_id,
            source="web_metadata",
            verification_state="verified" if stats["ok"] else "unverified",
            in_scope=identifier_in_scope(
                session, run.project_id, scope, host),
            metadata={"http": meta}, run_id=run.id,
            actor=run.requested_by)
        stats["assets_created"] += int(created)
        host_asset, _ = upsert_asset(
            session, run.project_id,
            asset_type="subdomain" if host.count(".") >= 3 else "domain",
            identifier=host, scope_id=run.scope_id,
            source="web_metadata",
            verification_state="verified",
            in_scope=identifier_in_scope(
                session, run.project_id, scope, host),
            run_id=run.id, actor=run.requested_by)
        add_relationship(
            session, run.project_id,
            source_asset_id=url_asset.id, target_asset_id=host_asset.id,
            relationship_type="hosts", source="web_metadata",
            evidence={"final_url": meta["final_url"],
                      "status": meta["status_code"], "run_id": run.id},
            run_id=run.id)
        stats["relationships"] += 1
        for tech in meta.get("technologies") or []:
            tname = tech.split(":", 1)[0].lower()
            tech_asset, _ = upsert_asset(
                session, run.project_id, asset_type="technology",
                identifier=tname, source="web_metadata",
                verification_state="verified",
                in_scope=False,  # technologies aren't scope targets
                metadata={"detail": tech.split(":", 1)[-1]},
                run_id=run.id, actor=run.requested_by)
            add_relationship(
                session, run.project_id,
                source_asset_id=url_asset.id,
                target_asset_id=tech_asset.id,
                relationship_type="uses_technology",
                source="web_metadata",
                evidence={"observed": tech, "run_id": run.id},
                run_id=run.id)
            stats["relationships"] += 1
            stats["assets_created"] += 0
    return stats


_EXECUTORS = {
    "user_list": run_user_list,
    "dns_records": run_dns_records,
    "certificate_transparency": run_certificate_transparency,
    "domain_metadata": run_domain_metadata,
    "web_metadata": run_web_metadata,
}


def _cancelled(session: Session, run: SecurityDiscoveryRun,
               job_id: Optional[str] = None) -> bool:
    session.expire_all()
    fresh = session.get(SecurityDiscoveryRun, run.id)
    if fresh is None:
        return True
    if fresh.cancel_requested_at is not None:
        fresh.status = "cancelled"
        fresh.finished_at = _now()
        session.flush()
        return True
    if job_id:
        from app.database.models import Job
        job = session.get(Job, job_id)
        if job is not None and job.cancel_requested_at is not None:
            fresh.status = "cancelled"
            fresh.finished_at = _now()
            session.flush()
            return True
    return False


def execute_discovery_run(
    session: Session, run_id: str, *,
    job_id: Optional[str] = None,
    user_items: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Execute a discovery run. Re-validates every method through the
    14.1 engine at execution time — authorization may have changed since
    the request."""
    run = session.get(SecurityDiscoveryRun, run_id)
    if run is None:
        raise NotFoundError("Discovery run not found")
    if run.status in ("completed", "partial", "failed", "blocked",
                      "cancelled"):
        return {"run_id": run.id, "status": run.status}

    dis = sec.security_disabled(session, run.project_id)
    if dis:
        run.status = "blocked"
        run.error = f"security_disabled:{dis}"
        run.finished_at = _now()
        session.flush()
        return {"run_id": run.id, "status": "blocked",
                "reason": run.error}

    if _cancelled(session, run, job_id):
        return {"run_id": run.id, "status": "cancelled"}

    scope = session.get(SecurityAuthorizationScope, run.scope_id)
    if scope is None or scope.project_id != run.project_id:
        run.status = "blocked"
        run.error = "scope not found"
        run.finished_at = _now()
        session.flush()
        return {"run_id": run.id, "status": "blocked"}

    run.status = "running"
    run.started_at = _now()
    session.flush()

    stats: dict[str, Any] = {"methods": {}, "assets_seen": set()}
    blocked_methods: list[str] = []
    failed_methods: list[str] = []
    ran_any = False

    # The run's single enforcement assessment — transitioned to terminal
    # state at the end so rate/concurrency accounting stays honest.
    run_assessment_id = (run.assessment_ids_json or {}).get("assessment_id")
    run_assessment = (session.get(SecurityAssessment, run_assessment_id)
                      if run_assessment_id else None)

    def _finish_assessment(status: str,
                           error: Optional[str] = None) -> None:
        if (run_assessment is None
                or run_assessment.status in ("completed", "failed",
                                             "cancelled", "blocked")):
            return
        if run_assessment.status == "authorized":
            run_assessment.status = "running"
            run_assessment.started_at = run_assessment.started_at or _now()
        run_assessment.status = status
        run_assessment.finished_at = _now()
        if error:
            run_assessment.error = error[:500]
        session.flush()

    if run_assessment is not None and run_assessment.status == "authorized":
        run_assessment.status = "running"
        run_assessment.started_at = _now()
        session.flush()

    for method in run.methods_json or []:
        if _cancelled(session, run, job_id):
            _finish_assessment("cancelled", "run cancelled")
            return {"run_id": run.id, "status": "cancelled"}
        atype = METHOD_ASSESSMENT_TYPES.get(method)
        if not atype:
            failed_methods.append(method)
            continue
        # execution-time policy re-check for this method (pure eval)
        decision = sec.evaluate_assessment(
            session, run.project_id, scope_id=run.scope_id,
            assessment_type=atype,
            targets=run.targets_json or [], actor="worker")
        if not decision["allowed"]:
            blocked_methods.append(method)
            stats["methods"][method] = {
                "status": "blocked", "reason": decision["reason"]}
            sec.record_audit(
                session, run.project_id, "discovery_method_blocked",
                "worker", scope_id=run.scope_id,
                details={"run_id": run.id, "method": method,
                         "reason": decision["reason"]})
            continue
        try:
            if method == "user_list":
                mstats = run_user_list(session, run, scope,
                                       user_items or [])
            else:
                mstats = _EXECUTORS[method](session, run, scope)
            stats["methods"][method] = {"status": "completed",
                                        **mstats}
            ran_any = True
        except Exception as exc:
            logger.exception("discovery method %s failed", method)
            stats["methods"][method] = {
                "status": "failed", "error": str(exc)[:300]}
            failed_methods.append(method)

    # change tracking: assets under this scope not observed this run
    scope_assets = session.scalars(
        select(SecurityInventoryAsset).where(
            SecurityInventoryAsset.project_id == run.project_id,
            SecurityInventoryAsset.scope_id == run.scope_id,
            SecurityInventoryAsset.state == "active")
    ).all()
    # assets touched this run were flushed; detect via last_seen_at
    missed = [a for a in scope_assets
              if a.last_seen_at < (run.started_at or _now())]
    for a in missed:
        a.miss_count = (a.miss_count or 0) + 1
        if a.miss_count >= INACTIVE_AFTER_MISSES and a.state == "active":
            a.state = "inactive"
            _asset_event(session, run.project_id, a.id,
                         "marked_inactive", run_id=run.id,
                         details={"miss_count": a.miss_count})
        else:
            _asset_event(session, run.project_id, a.id,
                         "not_observed", run_id=run.id,
                         details={"miss_count": a.miss_count})
    session.flush()  # persist miss_count before any expire_all()
    stats["assets_missed"] = len(missed)

    # serialize stats (set not JSON-safe)
    out_stats = {k: v for k, v in stats.items() if k != "assets_seen"}
    out_stats["blocked_methods"] = blocked_methods
    out_stats["failed_methods"] = failed_methods

    if _cancelled(session, run, job_id):
        _finish_assessment("cancelled", "run cancelled")
        return {"run_id": run.id, "status": "cancelled"}

    if blocked_methods and not ran_any and failed_methods:
        run.status = "failed"
    elif blocked_methods and not ran_any:
        run.status = "blocked"
    elif failed_methods and ran_any:
        run.status = "partial"
    elif failed_methods and not ran_any:
        run.status = "failed"
    else:
        run.status = "completed"
    _finish_assessment(
        {"completed": "completed", "partial": "completed",
         "blocked": "blocked", "failed": "failed",
         "cancelled": "cancelled"}[run.status],
        run.error)
    run.stats_json = json.loads(json.dumps(out_stats, default=str))
    run.finished_at = _now()
    session.flush()
    sec.record_audit(
        session, run.project_id, "discovery_finished", "worker",
        scope_id=run.scope_id,
        details={"run_id": run.id, "status": run.status,
                 "stats": out_stats})
    session.flush()
    return {"run_id": run.id, "status": run.status,
            "stats": out_stats}


# ── inventory queries ─────────────────────────────────────────────────────


def list_inventory(
    session: Session, project_id: str, *,
    asset_type: Optional[str] = None,
    state: Optional[str] = None,
    verification_state: Optional[str] = None,
    scope_id: Optional[str] = None,
    in_scope: Optional[bool] = None,
    q: Optional[str] = None,
    limit: int = 200, offset: int = 0,
) -> tuple[list[SecurityInventoryAsset], int]:
    query = select(SecurityInventoryAsset).where(
        SecurityInventoryAsset.project_id == project_id)
    count_q = select(func.count()).select_from(
        SecurityInventoryAsset).where(
        SecurityInventoryAsset.project_id == project_id)
    if asset_type:
        query = query.where(SecurityInventoryAsset.asset_type == asset_type)
        count_q = count_q.where(SecurityInventoryAsset.asset_type == asset_type)
    if state:
        query = query.where(SecurityInventoryAsset.state == state)
        count_q = count_q.where(SecurityInventoryAsset.state == state)
    if verification_state:
        query = query.where(
            SecurityInventoryAsset.verification_state == verification_state)
        count_q = count_q.where(
            SecurityInventoryAsset.verification_state == verification_state)
    if scope_id:
        query = query.where(SecurityInventoryAsset.scope_id == scope_id)
        count_q = count_q.where(SecurityInventoryAsset.scope_id == scope_id)
    if q:
        like = f"%{q.lower()}%"
        cond = SecurityInventoryAsset.identifier.ilike(like)
        query = query.where(cond)
        count_q = count_q.where(cond)
    total = session.scalar(count_q) or 0
    items = session.scalars(
        query.order_by(SecurityInventoryAsset.last_seen_at.desc())
        .offset(offset).limit(limit)).all()
    if in_scope is not None:
        # in_scope=False means scope_id IS NULL or metadata flag set
        items = [a for a in items
                 if (a.scope_id is not None) != (in_scope is False)]
    return list(items), total


def get_asset(session: Session, project_id: str,
              asset_id: str) -> SecurityInventoryAsset:
    a = session.get(SecurityInventoryAsset, asset_id)
    if a is None or a.project_id != project_id:
        raise NotFoundError("Inventory asset not found")
    return a


def asset_relationships(
    session: Session, project_id: str, asset_id: str,
) -> list[SecurityAssetRelationship]:
    return list(session.scalars(
        select(SecurityAssetRelationship).where(
            SecurityAssetRelationship.project_id == project_id,
            (SecurityAssetRelationship.source_asset_id == asset_id)
            | (SecurityAssetRelationship.target_asset_id == asset_id))
        .order_by(SecurityAssetRelationship.last_seen_at.desc())).all())


def asset_events(
    session: Session, project_id: str, asset_id: str, *,
    limit: int = 100,
) -> list[SecurityAssetEvent]:
    return list(session.scalars(
        select(SecurityAssetEvent).where(
            SecurityAssetEvent.project_id == project_id,
            SecurityAssetEvent.asset_id == asset_id)
        .order_by(SecurityAssetEvent.created_at.desc())
        .limit(limit)).all())


def list_runs(
    session: Session, project_id: str, *,
    status: Optional[str] = None, scope_id: Optional[str] = None,
    limit: int = 100, offset: int = 0,
) -> tuple[list[SecurityDiscoveryRun], int]:
    q = select(SecurityDiscoveryRun).where(
        SecurityDiscoveryRun.project_id == project_id)
    cq = select(func.count()).select_from(
        SecurityDiscoveryRun).where(
        SecurityDiscoveryRun.project_id == project_id)
    if status:
        q = q.where(SecurityDiscoveryRun.status == status)
        cq = cq.where(SecurityDiscoveryRun.status == status)
    if scope_id:
        q = q.where(SecurityDiscoveryRun.scope_id == scope_id)
        cq = cq.where(SecurityDiscoveryRun.scope_id == scope_id)
    total = session.scalar(cq) or 0
    items = session.scalars(
        q.order_by(SecurityDiscoveryRun.created_at.desc())
        .offset(offset).limit(limit)).all()
    return list(items), total


def get_run(session: Session, project_id: str,
            run_id: str) -> SecurityDiscoveryRun:
    r = session.get(SecurityDiscoveryRun, run_id)
    if r is None or r.project_id != project_id:
        raise NotFoundError("Discovery run not found")
    return r


def export_inventory(
    session: Session, project_id: str,
) -> dict[str, Any]:
    """Authorized-inventory export — only assets with a scope link plus
    explicitly flagged in-scope manual imports are included."""
    assets, _ = list_inventory(session, project_id, limit=10000)
    authorized = [
        a for a in assets
        if a.scope_id is not None
        or not (a.metadata_json or {}).get("out_of_scope")]
    rels = list(session.scalars(
        select(SecurityAssetRelationship).where(
            SecurityAssetRelationship.project_id == project_id)).all())
    return {
        "project_id": project_id,
        "exported_at": _now().isoformat(),
        "asset_count": len(authorized),
        "assets": [
            {
                "id": a.id, "type": a.asset_type,
                "identifier": a.identifier,
                "scope_id": a.scope_id,
                "source": a.discovery_source,
                "verification_state": a.verification_state,
                "state": a.state, "risk_state": a.risk_state,
                "first_seen_at": a.first_seen_at.isoformat()
                if a.first_seen_at else None,
                "last_seen_at": a.last_seen_at.isoformat()
                if a.last_seen_at else None,
                "metadata": a.metadata_json,
            } for a in authorized],
        "relationships": [
            {
                "source": r.source_asset_id, "target": r.target_asset_id,
                "type": r.relationship_type,
                "evidence": r.evidence_json,
                "source_method": r.discovery_source,
            } for r in rels],
    }

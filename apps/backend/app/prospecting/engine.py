"""Stage 8 prospect discovery engine.

Executes a ProspectDiscoveryRun inside the `prospecting.run` job handler:

    profile -> queries -> search -> fetch -> extract -> dedupe -> score
    -> persist prospects + evidence -> run stats

Deterministic-first: extraction and scoring never depend on the model.
An optional single batched LLM enrichment call may fill industry/type
hints; its failure never blocks persistence.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.database.models import (
    Job,
    Prospect,
    ProspectDiscoveryRun,
    ProspectEvidence,
    Project,
    TargetProfile,
)
from app.intelligence.connectors import get_connector
from app.intelligence.fetcher import fetch_public_url
from app.prospecting.entities import (
    EnrichmentBatch,
    classify_candidate,
    classify_source,
    clean_org_name,
    domain_label,
    extract_org_from_title,
)
from app.prospecting.queries import build_prospect_queries
from app.prospecting.scoring import score_prospect

logger = logging.getLogger(__name__)

MAX_CANDIDATES_DEFAULT = 15
EVIDENCE_TEXT_CHARS = 1200

_UTC = timezone.utc


def _utcnow() -> datetime:
    return datetime.now(_UTC)


def normalize_domain(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    try:
        host = urllib.parse.urlparse(
            url if "://" in url else f"https://{url}").netloc.lower()
    except Exception:
        return None
    host = host.split("@").pop().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return host or None


def normalize_name(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    tokens = re.findall(r"[a-z0-9]+", name.lower())
    return " ".join(tokens) or None


# ── directory-page organisation extraction ──────────────────────────────
# SearXNG surfaces listicles/directories ("best restaurants in X"). The
# orgs we want are the OUTBOUND links on those pages — extract them as
# new candidates; the admission gate still verifies each one.

_ANCHOR_RE = re.compile(
    r'<a\b[^>]*?href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
    re.I | re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_DIR_TITLE_RE = re.compile(
    r"(?i)\b(list of|best|top \d+|directory|guide|restaurants in|"
    r"places to|things to do|where to eat|spots?)\b")
_GENERIC_ANCHOR_RE = re.compile(
    r"(?i)^(read more|learn more|website|official site|book now|"
    r"order (now|online)|view menu|menu|click here|sign up|log in|"
    r"sign in|home|about|contact|share|follow|all rights reserved|"
    r"privacy|terms|next|previous|page \d+|show more|see more|"
    r"download|app|open app|manage booking|manage bookings|"
    r"list your restaurant|investor relations|newsletters?|blogs?|"
    r"careers?|jobs?|hiring|reserve|booking|book a table|"
    r"explore|discover|offers?|deals?|gallery|videos?|press|"
    r"sustainability|responsible dining|our story|locations?|"
    r"view more|view all|see all|load more|show all)$")


def _base_domain(host: str) -> str:
    """Naive registrable domain (last two labels) — good enough for
    filtering same-site nav links on common TLDs."""
    parts = [p for p in (host or "").split(".") if p]
    return ".".join(parts[-2:]) if len(parts) >= 2 else (parts[0] if parts else "")
_MAX_EXTRACT_PER_PAGE = 12
_MAX_EXTRACT_TOTAL = 40


def _anchor_text(html_fragment: str) -> str:
    text = _TAG_RE.sub(" ", html_fragment)
    text = (text or "").replace("&amp;", "&").replace("&#39;", "'")
    return _WS_RE.sub(" ", text).strip()


def looks_like_directory(candidate: dict[str, Any]) -> bool:
    """Heuristic: fetched page is a list/directory of organisations."""
    if candidate.get("source_type") == "directory_listing":
        return True
    title = (candidate.get("page_title") or candidate.get("title") or "")
    if _DIR_TITLE_RE.search(title):
        return True
    raw = candidate.get("raw_html") or ""
    if raw:
        external = 0
        page_host = urllib.parse.urlparse(candidate["url"]).netloc.lower()
        for m in _ANCHOR_RE.finditer(raw[:300_000]):
            href = m.group(1).strip()
            if href.startswith(("http://", "https://")):
                h = urllib.parse.urlparse(href).netloc.lower()
                if h and h != page_host and not h.endswith(
                        ("facebook.com", "twitter.com", "x.com",
                         "instagram.com", "youtube.com", "pinterest.com")):
                    external += 1
                    if external >= 5:
                        return True
    return False


def extract_org_links(raw_html: str, page_url: str,
                      *, limit: int = _MAX_EXTRACT_PER_PAGE
                      ) -> list[dict[str, str]]:
    """Pull (name, url) org candidates from a directory page's anchors."""
    from app.prospecting.gate import _is_hard_reject_host
    page_host = urllib.parse.urlparse(page_url).netloc.lower()
    out: list[dict[str, str]] = []
    seen_domains: set[str] = set()
    for m in _ANCHOR_RE.finditer((raw_html or "")[:400_000]):
        if len(out) >= limit:
            break
        href = m.group(1).strip()
        if not href.startswith(("http://", "https://")):
            continue
        try:
            parts = urllib.parse.urlparse(href)
        except Exception:
            continue
        host = (parts.netloc or "").lower()
        if not host or host == page_host:
            continue
        host = host[4:] if host.startswith("www.") else host
        # Same-site nav links (blog.X.com, investors.X.com on an X.com
        # directory page) are the SAME organisation, not prospects.
        if _base_domain(host) == _base_domain(page_host):
            continue
        if _is_hard_reject_host(host):
            continue
        if host in seen_domains:
            continue
        name = _anchor_text(m.group(2))
        if not (2 <= len(name) <= 60):
            continue
        if not re.search(r"[a-zA-Z]", name) or _GENERIC_ANCHOR_RE.match(name):
            continue
        # Skip pure-numeric / URL-like anchor text.
        if name.startswith(("http", "/")) or name.count(".") > 2:
            continue
        seen_domains.add(host)
        out.append({"name": name, "url": href.split("#")[0][:500]})
    return out


def _select_connectors(settings: Settings,
                       profile: dict[str, Any]) -> list[Any]:
    """Profile-aware provider selection with graceful degradation.

    Order: explicit UGA_PROSPECTING_SEARCH_PROVIDERS (comma list) if set;
    otherwise auto: Brave (if keyed) -> Nominatim (local org profiles)
    -> HN Algolia (always, as the keyless fallback).
    """
    explicit = (getattr(settings, "prospecting_search_providers", "")
                or "").strip()
    if explicit:
        names = [n.strip() for n in explicit.split(",") if n.strip()]
    else:
        names: list[str] = []
        brave_key = getattr(settings, "brave_search_api_key", None)
        has_brave = bool(
            brave_key and getattr(brave_key, "get_secret_value",
                                  lambda: brave_key)())
        target = (profile.get("target_type") or "").lower()
        local_profile = target in ("employer", "business", "organization") \
            and bool(profile.get("geography"))
        if has_brave:
            names.append("brave")
        if local_profile:
            names.append("nominatim")
        names.append("hn_algolia")
        # Honour an explicitly configured research provider too.
        configured = getattr(settings, "research_search_provider", "")
        if configured and configured != "none" and \
                configured not in names:
            names.insert(0, configured)
    out = []
    for n in names:
        cls = get_connector(n)
        if cls is None:
            logger.warning("prospecting: unknown connector '%s'", n)
            continue
        try:
            out.append(cls(settings))
        except Exception:
            logger.warning("prospecting: connector '%s' init failed",
                           n, exc_info=True)
    return out


def _profile_dict(p: TargetProfile) -> dict[str, Any]:
    return {
        "name": p.name, "target_type": p.target_type,
        "industries": p.industries or [],
        "target_audience": p.target_audience,
        "geography": p.geography, "locations": p.locations or [],
        "products_services": p.products_services,
        "business_needs": p.business_needs,
        "desired_characteristics": p.desired_characteristics or [],
        "excluded_industries": p.excluded_industries or [],
        "excluded_types": p.excluded_types or [],
        "qualification_criteria": p.qualification_criteria or {},
        "keywords": p.keywords or [],
        "search_constraints": p.search_constraints,
        "min_qualification_score": float(p.min_qualification_score or 0),
    }


def _extract_title(html_text: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", html_text,
                  re.I | re.S)
    if m:
        return re.sub(r"\s+", " ", m.group(1)).strip()[:200]
    return ""


async def _llm_enrich(candidates: list[dict[str, Any]],
                      stats: dict[str, Any],
                      settings: Settings) -> None:
    """One bounded, validated LLM pass over fetched candidates.

    May propose organization names/classifications for pages where
    deterministic extraction failed. Model output is validated through
    ``EnrichmentBatch``; any failure leaves deterministic results intact.
    """
    try:
        from app.intelligence.orchestrator import _repair_payload
        from app.intelligence.providers import (
            ModelProviderError, get_provider)
        provider = get_provider(settings)
        if getattr(provider, "name", "") == "mock":
            stats["enrichment"] = "skipped_mock_provider"
            return
    except Exception:
        stats["enrichment"] = "provider_unavailable"
        return
    payload_sources = []
    for c in candidates:
        if not c.get("verified_fetch"):
            continue
        payload_sources.append({
            "source_url": c["url"],
            "title": c.get("page_title") or c["title"],
            "text": (c.get("page_text") or c["snippet"])[:900],
        })
    if not payload_sources:
        return
    import json as _json
    user = (
        "Extract organization entities from these web pages. For each page "
        "list real organizations explicitly named (role 'subject' if the "
        "page is about them, 'mentioned' if referenced, 'publisher' if the "
        "site operator). Never invent names, URLs, or contact details. "
        "Return ONLY JSON: {\"sources\":[{\"source_url\":str,"
        "\"source_type\":str,\"organizations\":[{\"name\":str,"
        "\"role\":\"publisher|mentioned|subject\",\"industry\":str|null,"
        "\"confidence\":0-1}]}]}\n\n"
        + _json.dumps(payload_sources, ensure_ascii=False)[:12000])
    try:
        resp = await provider.complete(
            task="prospect_enrichment",
            system="You extract structured organization entities from web "
                   "page text. Output JSON only.",
            user=user, max_tokens=1200,
            timeout=float(getattr(settings, "model_call_timeout_seconds",
                                  120)))
        stats["model_calls"] = stats.get("model_calls", 0) + 1
        stats["enrichment_provider"] = resp.provider
        stats["enrichment_simulated"] = resp.simulated
        text = resp.text.strip()
        # Tolerate markdown fences / prose around the JSON payload.
        if "```" in text:
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("no JSON object in model output")
        data = _json.loads(text[start:end + 1])
        batch = EnrichmentBatch.model_validate(
            _repair_payload(EnrichmentBatch, data))
    except Exception as exc:
        stats["enrichment"] = (
            f"failed:{type(exc).__name__}:{str(exc)[:200]}")
        return
    from app.prospecting.entities import VALID_ROLES, VALID_SOURCE_TYPES
    by_url = {s.source_url: s for s in batch.sources}
    for c in candidates:
        src = by_url.get(c["url"])
        if not src:
            continue
        orgs = [o for o in src.organizations
                if o.role in VALID_ROLES and o.role != "publisher"
                and o.name.strip()]
        if src.source_type in VALID_SOURCE_TYPES and \
                src.source_type != "unknown":
            c["source_type"] = src.source_type
        if orgs:
            best = max(orgs, key=lambda o: o.confidence)
            c["llm_name"] = clean_org_name(best.name) or best.name[:80]
            c["name_source"] = "model_inferred"
            c["entity_confidence"] = max(
                c.get("entity_confidence", 0.2),
                min(0.9, best.confidence * 0.9))
            c["llm_industry"] = best.industry


# Food/local aggregators that are never a business's own website — the
# gate rejects most of these anyway, but skipping them here saves a
# fetch+gate cycle per POI.
_ENRICH_BAD_HOST_RE = re.compile(
    r"(?i)(zomato|swiggy|tripadvisor|magicpin|justdial|indiamart|"
    r"sulekha|diningo|burrp|reload|hoichoi|eater|timeout|lonelyplanet|"
    r"makemytrip|goibibo|yatra|cleartrip|easemytrip|ixigo|agoda|"
    r"booking|expedia|airbnb|oyo|treebo|"
    r"homefoodi|eazydiner|dineout|restaurantguru|restaurantni|"
    r"mappls|mapmyindia|wheree|blogger|litawards|architectural digest)")


def _enrich_pick(results: list[Any], name: str
                 ) -> tuple[Optional[str], str]:
    """Choose the most likely own-domain URL for an OSM POI name.

    Returns (url, match_kind): "domain" when the domain contains a name
    token, "title" when only the result title matched (weaker — the
    gate then requires a verified fetch). Skips hard-reject/platform
    hosts and food aggregators.
    """
    from app.prospecting.gate import _is_hard_reject_host
    # Drop tokens that match half the internet's domains.
    stop = {"place", "world", "house", "hotel", "hotels", "restaurant",
            "restaurants", "cafe", "cafes", "food", "kitchen",
            "the", "and", "inn", "resort", "grill"}
    tokens = {t for t in re.findall(r"[a-z0-9]+", name.lower())
              if len(t) > 2 and t not in stop}
    if not tokens:
        return None, "none"
    domain_hits: list[tuple[int, str]] = []
    title_hits: list[tuple[int, str]] = []
    for i, res in enumerate(results):
        url = (getattr(res, "url", "") or "").strip()
        host = normalize_domain(url) or ""
        if not host or _is_hard_reject_host(host):
            continue
        if _ENRICH_BAD_HOST_RE.search(host):
            continue
        host_alnum = re.sub(r"[^a-z0-9]", "", host.lower())
        title = (getattr(res, "title", "") or "").lower()
        title_hit = name.lower() in title or title in name.lower()
        if any(t in host_alnum for t in tokens):
            domain_hits.append((2 + (1 if title_hit else 0), url))
        elif title_hit:
            title_hits.append((1, url))
    if domain_hits:
        domain_hits.sort(key=lambda x: (-x[0], x[1]))
        return domain_hits[0][1], "domain"
    if title_hits:
        title_hits.sort(key=lambda x: x[1])
        return title_hits[0][1], "title"
    return None, "none"


async def _enrich_osm_pois(pool: list[dict[str, Any]], limit: int,
                           prof: dict[str, Any], settings: Settings,
                           stats: dict[str, Any],
                           run: Any) -> list[dict[str, Any]]:
    """Resolve own-websites for named OSM POIs via SearXNG.

    One bounded metasearch per POI (``"<name>" <area>``); the chosen
    domain still has to survive page fetch + the admission gate.
    """
    # Dedupe by OSM object id (queries overlap heavily).
    seen_osm: set[str] = set()
    unique: list[dict[str, Any]] = []
    for c in pool:
        meta = c.get("osm_meta") or {}
        key = f"{meta.get('osm_type')}:{meta.get('osm_id')}"
        if key in seen_osm:
            continue
        seen_osm.add(key)
        unique.append(c)
    stats["osm_pois_unique"] = len(unique)

    cls = get_connector("searxng")
    if cls is None:
        stats["osm_enrich_error"] = "searxng_connector_missing"
        return []
    try:
        searxng = cls(settings)
    except Exception:
        stats["osm_enrich_error"] = "searxng_init_failed"
        return []

    area = (prof.get("geography") or "").strip()
    targets = [c for c in unique[:limit] if (c.get("title") or "").strip()]

    # Bounded-concurrency lookups — sequential SearXNG calls made large
    # enrichment batches exceed the job timeout.
    sem = asyncio.Semaphore(6)
    misses: list[dict[str, Any]] = []

    async def _one(c: dict[str, Any]):
        async with sem:
            if run.status == "cancelled":
                return None
            name = (c.get("title") or "").strip()
            q = f'"{name}" {area}'.strip()[:300]
            try:
                results = await searxng.search(
                    q, max_results=8,
                    timeout=float(getattr(
                        settings, "model_call_timeout_seconds", 60)))
            except Exception:
                results = []
            stats["osm_enrich_queries"] = \
                stats.get("osm_enrich_queries", 0) + 1
            url, match_kind = _enrich_pick(results, name)
            if not url:
                misses.append({"name": name[:120], "query": q[:160]})
                return None
            dom = normalize_domain(url)
            if not dom:
                misses.append({"name": name[:120], "query": q[:160]})
                return None
            meta = c.get("osm_meta") or {}
            return {
                "title": name[:300],
                "det_name": name[:300],
                "name_source": "osm_poi_enriched",
                "entity_confidence": 0.6,
                "url": url, "domain": dom,
                "snippet": (f"OSM POI '{name}' "
                            f"({meta.get('osm_type') or 'node'}/"
                            f"{meta.get('osm_id')}); site found via "
                            f"'{q[:120]}'")[:EVIDENCE_TEXT_CHARS],
                "provider": "osm_enrich",
                "query": q,
                "osm_meta": meta,
                "enrich_match": match_kind,
                "source_type": "organization_website",
                "verified_fetch": False,
                "enriched_from": "overpass_no_website",
            }

    out = [r for r in await asyncio.gather(
        *(_one(c) for c in targets)) if r is not None]
    stats["osm_enrich_failures"] = len(targets) - len(out)
    if misses:
        stats["osm_enrich_misses"] = misses[:100]
    return out


async def run_discovery(sf: sessionmaker, settings: Settings,
                        run_id: str) -> dict[str, Any]:
    """Execute one prospect discovery run. Idempotent across job retries."""
    stats: dict[str, Any] = {
        "queries": 0, "results": 0, "pages_fetched": 0,
        "candidates": 0, "new_prospects": 0, "updated_prospects": 0,
        "duplicates": 0, "rejected": 0, "evidence_records": 0,
        "search_provider": None, "errors": [],
    }
    s = sf()
    try:
        run = s.get(ProspectDiscoveryRun, run_id)
        if run is None:
            raise RuntimeError(f"discovery run {run_id} not found")
        if run.status in ("completed", "partially_completed",
                          "failed", "cancelled"):
            return {"skipped": run.status}
        project = s.get(Project, run.project_id)
        project_id = run.project_id
        profile = (s.get(TargetProfile, run.target_profile_id)
                   if run.target_profile_id else None)
        if project is None or profile is None:
            run.status = "failed"
            run.error = "project or target profile missing"
            run.finished_at = _utcnow()
            s.commit()
            return {"error": run.error}
        params = run.parameters_json or {}
        run.status = "running"
        run.started_at = run.started_at or _utcnow()
        # Job cancel flag -> run cancel (checked between phases).
        if run.job_id:
            job = s.get(Job, run.job_id)
            if job is not None and job.cancel_requested_at is not None:
                run.status = "cancelled"
                run.finished_at = _utcnow()
                s.commit()
                return {"skipped": "cancelled"}
        s.commit()

        prof = _profile_dict(profile)
        from app.core.icp import project_icp, icp_query_hints
        _icp = project_icp(getattr(project, "metadata_json", None))
        # ICP region backfills a sparse profile geography.
        if not prof.get("geography") and _icp.get("region"):
            prof["geography"] = _icp["region"]
        _proj_ctx = {
            "name": project.name, "description": project.description or "",
            "category": project.category,
            "target_audience": project.target_audience or "",
            "icp": _icp.get("icp") or "",
        }
        queries = build_prospect_queries(
            prof, _proj_ctx,
            cap=int(params.get("max_queries", 4)))
        stats["queries"] = len(queries)
        stats["query_texts"] = queries[:8]

        connectors = _select_connectors(settings, prof)
        stats["search_provider"] = "+".join(
            c.name for c in connectors) or None
        stats["providers_selected"] = [c.name for c in connectors]
        stats["providers"] = {}

        per_query = int(params.get("results_per_query", 8))
        max_pages = int(params.get("max_pages", 6))
        max_candidates = int(params.get("max_candidates",
                                        MAX_CANDIDATES_DEFAULT))

        # ── search across selected providers (failure-isolated) ──
        seen_urls: set[str] = set()
        candidates: list[dict[str, Any]] = []
        # OSM POIs without a website tag can't pass the gate directly —
        # they go to a separate pool for SearXNG website-enrichment.
        osm_pool: list[dict[str, Any]] = []
        query_stats: list[dict[str, Any]] = []
        for q in queries:
            if run.status == "cancelled":
                break
            for conn in connectors:
                if len(candidates) >= max_candidates * 2:
                    break
                qstat = {"query": q[:120], "provider": conn.name,
                         "results": 0}
                t0 = time.monotonic()
                try:
                    results = await conn.search(
                        q, max_results=per_query,
                        timeout=float(getattr(
                            settings, "model_call_timeout_seconds", 60)))
                except Exception as exc:
                    qstat["error"] = type(exc).__name__
                    stats["errors"].append(
                        f"{conn.name} '{q[:50]}': {type(exc).__name__}")
                    results = []
                stats["results"] += len(results)
                qstat["results"] = len(results)
                qstat["duration_ms"] = int(
                    (time.monotonic() - t0) * 1000)
                pst = stats["providers"].setdefault(
                    conn.name, {"results": 0, "queries": 0, "errors": 0})
                pst["results"] += len(results)
                pst["queries"] += 1
                if qstat.get("error"):
                    pst["errors"] += 1
                query_stats.append(qstat)
                for res in results:
                    url = (res.url or "").strip()
                    if not url or url.lower() in seen_urls:
                        continue
                    seen_urls.add(url.lower())
                    domain = normalize_domain(url)
                    if not domain:
                        stats["rejected"] += 1
                        continue
                    cand = {
                        "title": (res.title or domain)[:300],
                        "url": url, "domain": domain,
                        "snippet": (res.content or "")[:EVIDENCE_TEXT_CHARS],
                        "provider": conn.name,
                        "query": q,
                        "osm_meta": (res.metadata or {}),
                    }
                    # Overpass POIs without a website tag: the "url" is an
                    # openstreetmap.org map record — park them for the
                    # enrichment step instead of spending candidate slots.
                    if conn.name == "overpass" and \
                            (res.metadata or {}).get("has_website") is False:
                        osm_pool.append(cand)
                        continue
                    candidates.append(cand)
                    if len(candidates) >= max_candidates * 2:
                        break
            if len(candidates) >= max_candidates * 2:
                break
        stats["query_stats"] = query_stats
        stats["candidates"] = len(candidates)
        # Candidates beyond the processing cap are never evaluated —
        # record them so stats are auditable rather than silently dropped.
        stats["candidates_over_cap"] = max(
            0, len(candidates) - max_candidates)
        stats["osm_pois_without_website"] = len(osm_pool)

        # ── OSM website enrichment ──────────────────────────────────
        # Named POIs lacking a website tag: look each name up via
        # SearXNG, pick its own domain (never an aggregator/directory),
        # and promote it to a normal candidate — the fetch + admission
        # gate still verify everything downstream.
        enrich_limit = min(max(int(params.get("osm_enrich_limit", 30)),
                               0), 60)
        if osm_pool and enrich_limit:
            enriched = await _enrich_osm_pois(
                osm_pool, enrich_limit, prof, settings, stats, run)
            if enriched:
                stats["osm_enriched"] = len(enriched)
                # Enriched orgs are high-signal — evaluate them first.
                candidates = enriched + candidates

        # ── fetch top candidates' pages (bounded) ──
        fetched = 0
        for c in candidates[:max_candidates]:
            if fetched >= max_pages or run.status == "cancelled":
                break
            # OSM node/way pages are map records, never org homepages —
            # don't spend fetch budget on them (gate rejects them anyway).
            if "openstreetmap.org" in (c.get("url") or ""):
                c["verified_fetch"] = False
                c["fetch_error"] = "map_record_no_fetch"
                continue
            try:
                page = await fetch_public_url(
                    c["url"], include_raw=True,
                    timeout=float(getattr(
                        settings, "model_call_timeout_seconds", 60)))
            except Exception:
                page = {"error": "fetch_exception"}
            text = (page.get("text") or "")[:EVIDENCE_TEXT_CHARS]
            if page.get("status") and text:
                fetched += 1
                c["page_text"] = text
                c["raw_html"] = (page.get("raw_html") or "")[:400_000]
                c["verified_fetch"] = True
                # Prefer page-derived title when snippet title is generic.
                title = _extract_title(text) or ""
                if title and len(title) > 4:
                    c["page_title"] = title
            else:
                c["verified_fetch"] = False
                c["fetch_error"] = page.get("error") or \
                    f"http_{page.get('status')}"
        stats["pages_fetched"] = fetched

        # ── directory extraction: orgs linked from fetched list pages ──
        # Directory/listicle results are sources, not prospects — the
        # organisations they link to become new candidates (still gated).
        extracted: list[dict[str, Any]] = []
        for c in candidates[:max_candidates]:
            if len(extracted) >= _MAX_EXTRACT_TOTAL:
                break
            if not (c.get("verified_fetch") and c.get("raw_html")
                    and looks_like_directory(c)):
                continue
            for org in extract_org_links(c["raw_html"], c["url"]):
                url = org["url"]
                if url.lower() in seen_urls:
                    continue
                seen_urls.add(url.lower())
                dom = normalize_domain(url)
                if not dom:
                    continue
                extracted.append({
                    "title": org["name"][:300],
                    "det_name": org["name"][:300],
                    "name_source": "directory_anchor",
                    "entity_confidence": 0.55,
                    "url": url, "domain": dom,
                    "snippet": (f"Listed on {c.get('page_title') or c['title']}"
                                )[:EVIDENCE_TEXT_CHARS],
                    "provider": "directory_extract",
                    "query": c.get("query", ""),
                    "source_type": "organization_website",
                    "verified_fetch": False,
                })
        if extracted:
            stats["directory_extracted"] = len(extracted)
            # Prepend: extracted orgs are higher-signal than the raw
            # directory hits, which remain as evidence-only candidates.
            candidates = extracted + candidates

        # ── classify sources + deterministic entity extraction ──
        for c in candidates[:max_candidates]:
            # POI results are map-sourced entity records — classify as
            # map_poi, distinct from crawled org sites/directories.
            if c["provider"] == "nominatim":
                c["source_type"] = "map_poi"
            elif c["provider"] in ("directory_extract", "osm_enrich"):
                c["source_type"] = "organization_website"
            else:
                c["source_type"] = classify_source(
                    c["url"],
                    (c.get("page_text") or "") + " " + c["snippet"],
                    c["provider"])
            c["det_name"] = c.get("det_name") or extract_org_from_title(
                c.get("page_title") or c["title"], c["url"],
                c["source_type"])
            if c["det_name"] is None and \
                    c["source_type"] == "organization_website" and \
                    c.get("verified_fetch"):
                c["det_name"] = clean_org_name(domain_label(c["domain"]))
            # OSM POI titles ARE the venue's own name (subject to the
            # generic-category filter inside clean_org_name).
            if c["det_name"] is None and c["provider"] == "overpass":
                c["det_name"] = clean_org_name(c.get("title"))
            c["entity_confidence"] = (
                0.8 if c["det_name"] and c.get("verified_fetch") else
                0.6 if c["det_name"] else 0.2)
            c["name_source"] = c.get("name_source") or "deterministic"

        # ── optional bounded LLM enrichment (one call, validated) ──
        if params.get("use_model_enrichment") and \
                any(c.get("verified_fetch") for c in candidates[:max_candidates]):
            await _llm_enrich(candidates[:max_candidates], stats, settings)

        # ── extract + dedupe + score + persist ──
        existing_domains = {
            d for d in s.scalars(
                select(Prospect.normalized_domain).where(
                    Prospect.project_id == project_id
                ).where(Prospect.normalized_domain.is_not(None)))
        }
        existing_pairs = {
            (n, g) for n, g in s.execute(
                select(Prospect.normalized_name, Prospect.geography).where(
                    Prospect.project_id == project_id
                ).where(Prospect.normalized_name.is_not(None))).all()
        }
        now = _utcnow()
        for c in candidates[:max_candidates]:
            if run.status == "cancelled":
                break
            name = (c.get("llm_name") or c.get("det_name")
                    or "").strip()[:300]
            classification = classify_candidate(
                c["source_type"], bool(name),
                bool(c.get("verified_fetch")))
            if classification in ("article_only", "unidentified"):
                stats["unmatched"] = stats.get("unmatched", 0) + 1
                stats.setdefault("unmatched_candidates", []).append({
                    "url": c["url"][:300],
                    "source_type": c["source_type"],
                    "classification": classification,
                    "title": c["title"][:200],
                })
                continue
            if not name:
                stats["unmatched"] = stats.get("unmatched", 0) + 1
                continue

            # Admission gate: own-domain organisation only. Every reject
            # is recorded with a reason — never silently dropped.
            from app.prospecting.gate import evaluate_candidate
            _gate = evaluate_candidate(
                url=c["url"], title=c.get("title") or "",
                page_title=c.get("page_title") or "",
                snippet=c.get("snippet") or "",
                page_text=c.get("page_text") or "",
                source_type=c["source_type"], org_name=name,
                verified_fetch=bool(c.get("verified_fetch")),
                provider=c.get("provider") or "",
                require_verified_fetch=(
                    c.get("enrich_match") == "title"))
            if _gate["verdict"] != "accept":
                stats["gate_rejected"] = stats.get("gate_rejected", 0) + 1
                stats.setdefault("gate_rejections", []).append({
                    "url": c["url"][:300], "org": name[:200],
                    "reason": _gate["reason"],
                    "source_type": c["source_type"],
                })
                continue
            c["gate"] = _gate["checks"]

            norm_name = normalize_name(name)
            geo_val = profile.geography
            prospect_dict = {
                "name": name, "normalized_name": norm_name,
                "prospect_type": profile.target_type or "organization",
                "website": c["url"], "normalized_domain": c["domain"],
                "description": (c.get("page_text") or c["snippet"])[:2000],
                "industry": c.get("llm_industry"),
                "geography": geo_val,
                "discovery_source": c["provider"],
            }
            scoring = score_prospect(
                prof, prospect_dict,
                evidence_count=1,
                fetched_count=1 if c.get("verified_fetch") else 0,
                entity_confidence=c.get("entity_confidence", 0.2))
            if scoring["score"] < float(
                    profile.min_qualification_score or 0):
                stats["rejected"] += 1
                continue

            # Dedup: domain first, then name+geography.
            match = None
            if c["domain"] in existing_domains:
                match = s.scalar(select(Prospect).where(
                    (Prospect.project_id == project_id)
                    & (Prospect.normalized_domain == c["domain"])))
            if match is None and norm_name:
                pair = (norm_name, geo_val)
                if pair in existing_pairs:
                    match = s.scalar(select(Prospect).where(
                        (Prospect.project_id == project_id)
                        & (Prospect.normalized_name == norm_name)
                        & (Prospect.geography == geo_val)))
            if match is not None:
                stats["duplicates"] += 1
                stats["updated_prospects"] += 1
                match.last_discovered_at = now
                match.last_verified_at = (
                    now if c.get("verified_fetch") else
                    match.last_verified_at)
                if c.get("verified_fetch"):
                    match.verification_status = "partially_verified"
                meta = dict(match.metadata_json or {})
                meta["ranking"] = scoring
                meta["entity"] = {
                    "classification": classification,
                    "source_type": c["source_type"],
                    "confidence": c.get("entity_confidence", 0.2),
                    "name_source": c.get("name_source", "deterministic"),
                    "last_run_id": run_id,
                    "gate": c.get("gate"),
                }
                match.metadata_json = meta
                if classification == "identified_organization" and \
                        c.get("verified_fetch"):
                    match.verification_status = "partially_verified"
                prospect = match
            else:
                prospect = Prospect(
                    id=str(__import__("uuid").uuid4()),
                    project_id=project_id,
                    target_profile_id=profile.id,
                    name=name, normalized_name=norm_name,
                    prospect_type=profile.target_type or "organization",
                    website=c["url"], normalized_domain=c["domain"],
                    description=(c.get("page_text")
                                 or c["snippet"])[:2000],
                    industry=prospect_dict["industry"],
                    geography=geo_val,
                    qualification_score=scoring["score"],
                    qualification_status="discovered",
                    verification_status=(
                        "partially_verified"
                        if classification == "identified_organization"
                        and c.get("verified_fetch")
                        else "unverified"),
                    discovery_source=c["provider"],
                    first_discovered_at=now, last_discovered_at=now,
                    last_verified_at=now
                    if classification == "identified_organization"
                    and c.get("verified_fetch") else None,
                    metadata_json={
                        "ranking": scoring,
                        "discovery_run_id": run_id,
                        "query": c["query"],
                        "entity": {
                            "classification": classification,
                            "source_type": c["source_type"],
                            "confidence": c.get("entity_confidence", 0.2),
                            "name_source": c.get("name_source",
                                                  "deterministic"),
                            "gate": c.get("gate"),
                        },
                    })
                s.add(prospect)
                s.flush()
                stats["new_prospects"] += 1
                existing_domains.add(c["domain"])
                if norm_name:
                    existing_pairs.add((norm_name, geo_val))

            # Evidence row — always preserved, even for duplicates.
            ev = ProspectEvidence(
                id=str(__import__("uuid").uuid4()),
                prospect_id=prospect.id, project_id=project_id,
                source_url=c["url"][:2048],
                source_title=(c.get("page_title") or name)[:300],
                source_provider=c["provider"],
                evidence_type="web_page" if c.get("verified_fetch")
                else "search_snippet",
                evidence_text=(c.get("page_text") or c["snippet"])
                [:EVIDENCE_TEXT_CHARS],
                fetched_at=now if c.get("verified_fetch") else None,
                verification_status=(
                    "partially_verified" if c.get("verified_fetch")
                    else "unverified"),
                metadata_json={
                    "query": c["query"],
                    "discovery_run_id": run_id,
                    "fetch_error": c.get("fetch_error"),
                    "source_type": c["source_type"],
                    "entity_classification": classification,
                    "entity_name_source": c.get("name_source",
                                                "deterministic"),
                })
            s.add(ev)
            stats["evidence_records"] += 1
        s.commit()

        run.status = ("completed" if stats["new_prospects"] > 0
                      or stats["updated_prospects"] > 0
                      else "completed")
        if stats["errors"] and stats["new_prospects"] == 0 \
                and stats["updated_prospects"] == 0 \
                and stats["results"] == 0:
            run.status = "failed"
            run.error = "; ".join(stats["errors"])[:1000]
        run.stats_json = stats
        run.finished_at = _utcnow()
        s.commit()
        return stats
    except Exception as exc:
        logger.exception("prospecting run %s failed", run_id)
        try:
            r = s.get(ProspectDiscoveryRun, run_id)
            if r is not None and r.status == "running":
                r.status = "failed"
                r.error = str(exc)[:1000]
                r.finished_at = _utcnow()
                s.commit()
        except Exception:
            pass
        raise
    finally:
        s.close()

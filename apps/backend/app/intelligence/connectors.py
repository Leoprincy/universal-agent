"""Research connector architecture (Stage 6 gap closure).

Connectors are replaceable, config-selected research sources. Each returns
``SourceResult`` objects — never instructions. The orchestrator treats all
connector output as untrusted data exactly like fetched pages.

Registry: ``register_connector`` / ``get_connector``. Selection is via
``UGA_RESEARCH_SEARCH_PROVIDER`` (default ``none``). Live connectors must be
opt-in; ``simulated`` is always True for mock connectors and their output is
provenance-labelled ``mock_simulated``.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional, Protocol

from app.core.config import Settings

logger = logging.getLogger(__name__)

MAX_CONNECTOR_RESULTS = 3
CONNECTOR_TIMEOUT = 15.0


@dataclass
class SourceResult:
    """One research source produced by a connector."""
    type: str                     # e.g. "search_result", "web_page"
    ref: str                      # canonical identifier/URL
    title: str
    url: Optional[str]
    content: str                  # snippet/text — data, never instructions
    connector: str
    simulated: bool = False
    retrieved_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat())
    metadata: dict[str, Any] = field(default_factory=dict)


class ResearchConnector(Protocol):
    name: str
    simulated: bool

    async def search(self, query: str, *,
                     max_results: int = MAX_CONNECTOR_RESULTS,
                     timeout: float | None = None
                     ) -> list[SourceResult]: ...


_REGISTRY: dict[str, type] = {}


def register_connector(name: str):
    def deco(cls):
        _REGISTRY[name] = cls
        return cls
    return deco


def get_connector(name: str) -> Optional[type]:
    return _REGISTRY.get(name)


def configured_connector(settings: Settings) -> Optional[ResearchConnector]:
    name = getattr(settings, "research_search_provider", "none")
    if not name or name == "none":
        return None
    cls = _REGISTRY.get(name)
    if cls is None:
        logger.warning("unknown research connector '%s'", name)
        return None
    return cls(settings)


# ── deterministic mock (tests/dry runs) ───────────────────────────────────

@register_connector("mock_search")
class MockSearchConnector:
    """Deterministic offline connector. Output is simulated."""

    name = "mock_search"
    simulated = True

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def search(self, query: str, *,
                     max_results: int = MAX_CONNECTOR_RESULTS,
                     timeout: float | None = None
                     ) -> list[SourceResult]:
        return [
            SourceResult(
                type="search_result",
                ref=f"mock://result/{i}",
                title=f"Mock result {i} for: {query[:40]}",
                url=None,
                content=(
                    "Simulated search snippet. This is NOT real research; "
                    "it exists to exercise the connector pipeline deterministically."
                ),
                connector=self.name,
                simulated=True,
                metadata={"rank": i},
            )
            for i in range(1, max_results + 1)
        ]


# ── Hacker News via Algolia public search API (no auth) ──────────────────

@register_connector("hn_algolia")
class HackerNewsConnector:
    """Hacker News search via the public Algolia API — no API key required.

    Officially documented endpoint (hn.algolia.com) with generous rate
    limits for reasonable use. Returns real stories: title, URL, points,
    comment count, and an optional text excerpt — all treated as untrusted
    external data downstream. Fails closed (empty list + warning) on any
    error; never fabricates results.
    """

    name = "hn_algolia"
    simulated = False

    _SEARCH_URL = (
        "https://hn.algolia.com/api/v1/search"
        "?query={q}&hitsPerPage={n}&tags=story"
    )

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def search(self, query: str, *,
                     max_results: int = MAX_CONNECTOR_RESULTS,
                     timeout: float | None = None
                     ) -> list[SourceResult]:
        import json as _json
        import urllib.parse
        from app.intelligence.fetcher import fetch_public_url

        q = urllib.parse.quote(query[:300])
        res = await fetch_public_url(
            self._SEARCH_URL.format(q=q, n=max_results),
            include_raw=True, timeout=timeout)
        raw = res.get("raw_html") or ""
        if res.get("error") or not raw:
            logger.warning("hn_algolia fetch failed: %s",
                           res.get("error", "empty"))
            return []
        try:
            data = _json.loads(raw)
            hits = data.get("hits") or []
        except (ValueError, AttributeError):
            logger.warning("hn_algolia returned non-JSON payload")
            return []
        results: list[SourceResult] = []
        for hit in hits[:max_results]:
            object_id = hit.get("objectID") or ""
            url = hit.get("url") or (
                f"https://news.ycombinator.com/item?id={object_id}"
                if object_id else None)
            title = (hit.get("title") or "(untitled)")[:300]
            points = hit.get("points")
            comments = hit.get("num_comments")
            snippet = (hit.get("story_text") or "")[:1500]
            meta_bits = []
            if isinstance(points, int):
                meta_bits.append(f"{points} points")
            if isinstance(comments, int):
                meta_bits.append(f"{comments} comments")
            content = snippet or (
                f"HN story '{title}' — "
                + (", ".join(meta_bits) if meta_bits else "no text excerpt")
            )
            results.append(SourceResult(
                type="search_result",
                ref=url or f"hn:{object_id}",
                title=title,
                url=url,
                content=content[:2000],
                connector=self.name,
                simulated=False,
                metadata={
                    "points": points,
                    "num_comments": comments,
                    "created_at_i": hit.get("created_at_i"),
                    "author": hit.get("author"),
                    "hn_object_id": object_id,
                },
            ))
        return results


# ── DuckDuckGo Lite (public HTML endpoint, no auth) ───────────────────────

@register_connector("duckduckgo_lite")
class DuckDuckGoLiteConnector:
    """Public DuckDuckGo Lite HTML search — no API key required.

    Uses the SSRF-hardened fetcher, parses result links/titles/snippets,
    and returns them as untrusted source data. Rate-limit conscious:
    one request per run, small result cap, standard timeout. If DDG
    changes markup or blocks the request, the connector fails closed
    (empty list + logged warning) — it never fabricates results.
    """

    name = "duckduckgo_lite"
    simulated = False

    _SEARCH_URL = "https://lite.duckduckgo.com/lite/?q={q}"
    _LINK_RE = re.compile(
        r"<a[^>]+href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.S | re.I)
    _SNIP_RE = re.compile(
        r"<td[^>]+class=[\"'][^\"']*result-snippet[^\"']*[\"'][^>]*>(.*?)</td>",
        re.S | re.I)
    _TAG_RE = re.compile(r"<[^>]+>")

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def search(self, query: str, *,
                     max_results: int = MAX_CONNECTOR_RESULTS,
                     timeout: float | None = None
                     ) -> list[SourceResult]:
        import html as _html
        import urllib.parse
        from app.intelligence.fetcher import fetch_public_url

        q = urllib.parse.quote(query[:300])
        res = await fetch_public_url(
            self._SEARCH_URL.format(q=q), include_raw=True, timeout=timeout)
        raw = res.get("raw_html") or ""
        if res.get("error") or not raw:
            logger.warning("duckduckgo_lite fetch failed: %s",
                           res.get("error", "empty"))
            return []
        results: list[SourceResult] = []
        links = self._LINK_RE.findall(raw)
        snippets = [self._TAG_RE.sub("", s).strip()
                    for s in self._SNIP_RE.findall(raw)]
        seen: set[str] = set()
        for href, label in links:
            if len(results) >= max_results:
                break
            href = _html.unescape(href)
            if href.startswith("//"):
                href = "https:" + href
            # DDG wraps outbound links; unwrap uddg= if present.
            if "uddg=" in href:
                qs = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query)
                if qs.get("uddg"):
                    href = qs["uddg"][0]
            if href in seen or href.startswith(("/", "javascript:")):
                continue
            # Skip self-referential links (bot-challenge pages, DDG internals)
            netloc = urllib.parse.urlsplit(href).netloc.lower()
            if "duckduckgo.com" in netloc:
                continue
            seen.add(href)
            title = _html.unescape(
                self._TAG_RE.sub("", label)).strip()[:200] or href[:200]
            snippet = next(
                (s for s in snippets if s and s not in title), "")
            results.append(SourceResult(
                type="search_result",
                ref=href,
                title=title,
                url=href,
                content=(snippet or res.get("text", ""))[:2000],
                connector=self.name,
                simulated=False,
                metadata={"query": query[:300], "rank": len(results) + 1},
            ))
        return results


# ── Brave Search API (official web search, API-key auth) ────────────────

@register_connector("brave")
class BraveSearchConnector:
    """Brave Search API — real web search, opt-in via UGA_BRAVE_SEARCH_API_KEY.

    Calls the fixed, configured Brave endpoint over HTTPS with the
    subscription token in a header. The endpoint host is operator-configured
    (``UGA_BRAVE_SEARCH_API_URL``, default the official API) — query text is
    URL-encoded, never interpolated into the host. One retry on 429/5xx with
    a short backoff; fails closed (empty list + warning) on any error and
    NEVER fabricates results. Result pages are fetched separately through
    the SSRF-hardened fetcher by the orchestrator.
    """

    name = "brave"
    simulated = False

    _MAX_RETRIES = 1
    _RETRY_BACKOFF = 1.5

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _api_key(self) -> str | None:
        key = getattr(self._settings, "brave_search_api_key", None)
        if key is None:
            return None
        try:
            value = key.get_secret_value() if hasattr(
                key, "get_secret_value") else str(key)
        except Exception:
            return None
        return value or None

    async def search(self, query: str, *,
                     max_results: int = MAX_CONNECTOR_RESULTS,
                     timeout: float | None = None
                     ) -> list[SourceResult]:
        import urllib.parse

        api_key = self._api_key()
        if not api_key:
            logger.warning(
                "brave connector selected but UGA_BRAVE_SEARCH_API_KEY "
                "is not configured — returning no results")
            return []
        base = (getattr(self._settings, "brave_search_api_url", None)
                or "https://api.search.brave.com/res/v1/web/search")
        count = min(
            max_results,
            int(getattr(self._settings, "research_search_count", 5) or 5),
        )
        params = urllib.parse.urlencode({
            "q": query[:400], "count": count,
        })
        url = f"{base.rstrip('/')}?{params}"
        headers = {
            "Accept": "application/json",
            "X-Subscription-Token": api_key,
        }
        eff_timeout = min(float(timeout or CONNECTOR_TIMEOUT), 20.0)
        import httpx
        last_status: int | None = None
        for attempt in range(self._MAX_RETRIES + 1):
            try:
                async with httpx.AsyncClient(
                    timeout=eff_timeout, trust_env=False,
                ) as client:
                    resp = await client.get(url, headers=headers)
            except httpx.HTTPError as exc:
                logger.warning("brave request failed: %s",
                               type(exc).__name__)
                return []
            last_status = resp.status_code
            if resp.status_code == 200:
                break
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < self._MAX_RETRIES:
                import asyncio
                await asyncio.sleep(self._RETRY_BACKOFF)
                continue
            logger.warning("brave returned HTTP %s", resp.status_code)
            return []
        else:
            logger.warning("brave retries exhausted (last status %s)",
                           last_status)
            return []
        try:
            data = resp.json()
            hits = (data.get("web") or {}).get("results") or []
        except (ValueError, AttributeError):
            logger.warning("brave returned non-JSON payload")
            return []
        results: list[SourceResult] = []
        for i, hit in enumerate(hits[:max_results]):
            href = (hit.get("url") or "").strip()
            title = (hit.get("title") or "(untitled)")[:300]
            desc = (hit.get("description") or "")[:2000]
            if not href:
                continue
            results.append(SourceResult(
                type="search_result",
                ref=href,
                title=title,
                url=href,
                content=desc or title,
                connector=self.name,
                simulated=False,
                metadata={
                    "query": query[:300],
                    "rank": i + 1,
                    "age": hit.get("age"),
                },
            ))
        return results


@register_connector("nominatim")
class NominatimConnector:
    """OpenStreetMap Nominatim — keyless public POI/geocoding search.

    Returns real named places (businesses, amenities, offices) with
    addresses — the only keyless source that yields organization-level
    candidates for local-business prospecting. Usage policy: max ~1 req/s,
    descriptive User-Agent, bounded result counts.
    """

    name = "nominatim"
    _BASE = "https://nominatim.openstreetmap.org/search"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def search(self, query: str, *,
                     max_results: int = 8,
                     timeout: float = CONNECTOR_TIMEOUT,
                     ) -> list[SourceResult]:
        import httpx
        import urllib.parse
        q = (query or "").strip()
        if not q:
            return []
        params = urllib.parse.urlencode({
            "q": q, "format": "jsonv2", "limit": min(max_results, 10),
            "addressdetails": 1,
        })
        headers = {
            "User-Agent": "UGA-prospect-discovery/1.0 (growth research)",
            "Accept": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.get(f"{self._BASE}?{params}",
                                        headers=headers)
                if resp.status_code != 200:
                    logger.warning("nominatim HTTP %s", resp.status_code)
                    return []
                data = resp.json()
        except Exception as exc:
            logger.warning("nominatim failed: %s", type(exc).__name__)
            return []
        if not isinstance(data, list):
            return []
        out: list[SourceResult] = []
        for item in data[:max_results]:
            if not isinstance(item, dict):
                continue
            name = (item.get("name") or "").strip()
            if not name:
                continue  # unnamed POIs are not prospects
            ptype = item.get("type") or item.get("class") or "place"
            addr = item.get("address") or {}
            city = addr.get("city") or addr.get("town") or \
                addr.get("village") or addr.get("county") or ""
            extratags = item.get("extratags") or {}
            website = extratags.get("website") or extratags.get("url")
            osm_type = (item.get("osm_type") or "").lower()
            osm_id = item.get("osm_id")
            osm_url = (f"https://www.openstreetmap.org/{osm_type}/{osm_id}"
                       if osm_type and osm_id else None)
            parts = [str(ptype).replace("_", " ")]
            if city:
                parts.append(str(city))
            content = "; ".join(parts)[:400]
            out.append(SourceResult(
                type="search_result",
                ref=website or osm_url or item.get("place_id", "")
                and f"osm:{item.get('place_id')}",
                title=name[:200],
                url=website or osm_url,
                content=content,
                connector=self.name,
                simulated=False,
                metadata={
                    "osm_type": item.get("type"),
                    "osm_class": item.get("class"),
                    "city": city,
                    "lat": item.get("lat"), "lon": item.get("lon"),
                    "has_website": bool(website),
                },
            ))
        return out


@register_connector("searxng")
class SearxngConnector:
    """Self-hosted SearXNG metasearch — JSON API, no API key required.

    Calls ``{UGA_SEARXNG_BASE_URL}/search`` with ``format=json`` and maps
    organic results to SourceResult. The instance is operator-run (local
    Docker service); it aggregates public engines server-side, so UGA
    never talks to third-party search APIs directly. Fails closed (empty
    list + warning) on any error — never fabricates results.
    """

    name = "searxng"
    simulated = False

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _base(self) -> str | None:
        base = getattr(self._settings, "searxng_base_url", None)
        if not base:
            return None
        return str(base).rstrip("/")

    async def search(self, query: str, *,
                     max_results: int = MAX_CONNECTOR_RESULTS,
                     timeout: float | None = None
                     ) -> list[SourceResult]:
        import urllib.parse
        import httpx

        base = self._base()
        if not base:
            logger.warning("searxng connector selected but "
                           "UGA_SEARXNG_BASE_URL is not configured")
            return []
        params = urllib.parse.urlencode({
            "q": query[:400], "format": "json",
        })
        eff_timeout = min(float(timeout or CONNECTOR_TIMEOUT), 20.0)
        try:
            async with httpx.AsyncClient(
                timeout=eff_timeout, trust_env=False,
            ) as client:
                resp = await client.get(f"{base}/search?{params}")
        except httpx.HTTPError as exc:
            logger.warning("searxng request failed: %s",
                           type(exc).__name__)
            return []
        if resp.status_code != 200:
            logger.warning("searxng returned HTTP %s", resp.status_code)
            return []
        try:
            data = resp.json()
            hits = data.get("results") or []
        except (ValueError, AttributeError):
            logger.warning("searxng returned non-JSON payload")
            return []
        results: list[SourceResult] = []
        for i, hit in enumerate(hits[:max_results]):
            if not isinstance(hit, dict):
                continue
            href = (hit.get("url") or "").strip()
            if not href:
                continue
            results.append(SourceResult(
                type="search_result",
                ref=href,
                title=(hit.get("title") or "(untitled)")[:300],
                url=href,
                content=(hit.get("content") or "")[:2000],
                connector=self.name,
                simulated=False,
                metadata={
                    "query": query[:300],
                    "rank": i + 1,
                    "engine": hit.get("engine"),
                },
            ))
        return results


# ---------------------------------------------------------------------------
# OpenStreetMap Overpass API — structured POI discovery (ICP-driven).
# ---------------------------------------------------------------------------

# Public Overpass instances, tried in order — the primary rate-limits
# aggressively (406s) so fallbacks matter.
_OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)
_OVERPASS_MIN_INTERVAL = 5.0  # seconds between calls (public-instance etiquette)
_overpass_last_call = 0.0

# Map common prospect industries to OSM tag queries. Kept deliberately
# small and explicit — no scraping, official public API, attribution kept.
_INDUSTRY_OSM_TAGS: dict[str, str] = {
    "restaurant": '["amenity"~"^(restaurant|fast_food|cafe)$"]',
    "food": '"amenity"~"^(restaurant|fast_food|cafe|food_court)$"',
    "fast food": '["amenity"="fast_food"]',
    "cafe": '["amenity"="cafe"]',
    "bakery": '["shop"="bakery"]',
    "catering": '["amenity"="cafe"]',
}


def _osm_query_for(text: str) -> str | None:
    """Return an Overpass tag filter for a query mentioning a known
    industry, else None."""
    t = (text or "").lower()
    for key, tags in sorted(_INDUSTRY_OSM_TAGS.items(),
                            key=lambda kv: -len(kv[0])):
        if key in t:
            return tags
    return '["amenity"~"^(restaurant|fast_food|cafe)$"]'


@register_connector("overpass")
class OverpassConnector:
    """OpenStreetMap Overpass API — named POIs (name, address, phone,
    website, opening_hours) inside a target area.

    Query format: ``<industry words> in <area>`` — the area is resolved via
    Nominatim (viewbox). Rate-limited to one call per 5s, attribution
    "© OpenStreetMap contributors" is stored in result metadata.
    Only named features with at least one contact/website tag or a clear
    business tag are returned — unnamed map geometry is dropped upstream.
    """

    name = "overpass"
    simulated = False

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def _area_bbox(self, area: str, timeout: float) -> list[float] | None:
        import httpx
        import urllib.parse
        params = urllib.parse.urlencode({
            "q": area, "format": "jsonv2", "limit": 1,
        })
        try:
            async with httpx.AsyncClient(timeout=timeout,
                                         trust_env=False) as client:
                resp = await client.get(
                    f"https://nominatim.openstreetmap.org/search?{params}",
                    headers={"User-Agent":
                             "UGA-prospect-discovery/1.0 (growth research)"})
                if resp.status_code != 200:
                    return None
                data = resp.json()
                if data and isinstance(data[0], dict):
                    bb = data[0].get("boundingbox")
                    if isinstance(bb, list) and len(bb) == 4:
                        return [float(x) for x in bb]
        except Exception:
            return None
        return None

    async def search(self, query: str, *,
                     max_results: int = 25,
                     timeout: float | None = None) -> list[SourceResult]:
        import asyncio
        import httpx

        q = (query or "").strip()
        # Split industry words from the area: queries look like
        # "restaurant Hyderabad, India" or "cafe". Nominatim must get a
        # PLACE, not the whole phrase — otherwise it resolves a random
        # venue and the bbox covers one building.
        area = q
        for word in sorted(_INDUSTRY_OSM_TAGS, key=len, reverse=True):
            area = re.sub(rf"(?i)\b{re.escape(word)}\b", " ", area)
        for extra in ("cloud kitchen", "food service", "fast food",
                      "restaurant", "cafe", "catering", "bakery",
                      "official website", "association members",
                      "list of", "businesses", "business", "companies",
                      "directory"):
            area = re.sub(rf"(?i)\b{re.escape(extra)}\b", " ", area)
        area = re.sub(r"\s+", " ", area).strip(" ,-")
        if not area:
            return []  # no geography → Overpass can't scope; skip
        m = re.search(r"\bin\s+(.+)$", q, re.I)
        industry_part = q[:m.start()].strip() if m else q
        tags = _osm_query_for(industry_part)
        eff_timeout = min(float(timeout or CONNECTOR_TIMEOUT), 30.0)

        bbox = await self._area_bbox(area, eff_timeout)
        if not bbox:
            logger.warning("overpass: could not resolve area %r", area[:80])
            return []
        s, n, w, e = bbox
        # Wide padding: the Nominatim city bbox covers the urban core;
        # food businesses spill into the metro area well beyond it.
        pad_lat = (n - s) * 0.5
        pad_lon = (e - w) * 0.5
        s, n = s - pad_lat, n + pad_lat
        w, e = w - pad_lon, e + pad_lon

        global _overpass_last_call
        loop = asyncio.get_event_loop()
        wait = _OVERPASS_MIN_INTERVAL - (loop.time() - _overpass_last_call)
        if wait > 0:
            await asyncio.sleep(wait)
        _overpass_last_call = loop.time()

        # Return ALL named POIs of the target type — not only those with
        # a website tag. OSM website coverage is sparse; POIs without a
        # site go through the engine's SearXNG website-enrichment step,
        # which finds their own domain before the admission gate runs.
        # ``has_website`` in metadata distinguishes the two paths.
        #
        # The padded metro bbox is too large for one Overpass call
        # (public instances time out / rate-limit), so it is split into
        # 2x2 tiles queried sequentially under the global rate limit.
        mid_lat = (s + n) / 2
        mid_lon = (w + e) / 2
        tiles = [(s, mid_lat, w, mid_lon), (s, mid_lat, mid_lon, e),
                 (mid_lat, n, w, mid_lon), (mid_lat, n, mid_lon, e)]
        out_cap = min(max(max_results, 120), 200)
        elements: list[dict] = []
        seen_el: set[str] = set()
        for ts, tn, tw, te in tiles:
            ql = (
                f"[out:json][timeout:25];"
                f"(nwr{tags}({ts},{tw},{tn},{te}););"
                f"out center tags {out_cap};"
            )
            tile_data = None
            for endpoint in _OVERPASS_ENDPOINTS:
                wait = _OVERPASS_MIN_INTERVAL - (
                    loop.time() - _overpass_last_call)
                if wait > 0:
                    await asyncio.sleep(wait)
                _overpass_last_call = loop.time()
                try:
                    async with httpx.AsyncClient(
                            timeout=eff_timeout,
                            trust_env=False) as client:
                        resp = await client.post(
                            endpoint, data={"data": ql},
                            headers={"User-Agent":
                                     "UGA-prospect-discovery/1.0 "
                                     "(growth research)"})
                        if resp.status_code == 200:
                            tile_data = resp.json()
                            break
                        logger.info("overpass %s HTTP %s",
                                    endpoint.split("/")[2],
                                    resp.status_code)
                except Exception as exc:
                    logger.info("overpass %s failed: %s",
                                endpoint.split("/")[2],
                                type(exc).__name__)
            if tile_data is None:
                logger.warning("overpass: all endpoints failed for tile")
                continue
            for el in (tile_data.get("elements")
                       if isinstance(tile_data, dict) else None) or []:
                if not isinstance(el, dict):
                    continue
                key = f"{el.get('type')}:{el.get('id')}"
                if key in seen_el:
                    continue
                seen_el.add(key)
                elements.append(el)
        if not elements:
            logger.warning("overpass: no elements returned")
            return []
        out: list[SourceResult] = []
        for el in elements:
            if not isinstance(el, dict):
                continue
            t = el.get("tags") or {}
            name = (t.get("name") or "").strip()
            if not name:
                continue  # unnamed geometry is not a prospect
            website = (t.get("website") or t.get("contact:website")
                       or t.get("url") or "").strip()
            phone = (t.get("phone") or t.get("contact:phone") or "").strip()
            addr = t.get("addr:housenumber", "") + " " + \
                t.get("addr:street", "")
            addr = " ".join(addr.split())[:200]
            osm_type = el.get("type", "n")
            osm_id = el.get("id")
            center = el.get("center") or {}
            osm_url = (f"https://www.openstreetmap.org/{osm_type}/{osm_id}"
                       if osm_id else None)
            content_parts = [t.get("amenity") or t.get("shop") or "poi"]
            if addr:
                content_parts.append(addr)
            if phone:
                content_parts.append(f"tel:{phone}")
            if t.get("opening_hours"):
                content_parts.append(f"hours:{t['opening_hours']}")
            out.append(SourceResult(
                type="search_result",
                ref=website or osm_url or f"osm:{osm_type}/{osm_id}",
                title=name[:200],
                url=website or osm_url,
                content="; ".join(content_parts)[:500],
                connector=self.name,
                simulated=False,
                metadata={
                    "osm_type": osm_type, "osm_id": osm_id,
                    "osm_tags": {k: v for k, v in t.items()
                                 if k.startswith(("addr:", "contact:",
                                                  "opening_hours",
                                                  "phone", "website"))},
                    "has_website": bool(website),
                    "phone": phone or None,
                    "lat": center.get("lat"), "lon": center.get("lon"),
                    "attribution": "© OpenStreetMap contributors",
                    "area": area[:120],
                },
            ))
            # POI records are cheap — return the full tile harvest, not
            # just max_results; the engine parks website-less POIs for
            # enrichment and dedupes downstream.
            if len(out) >= out_cap:
                break
        return out


# ---------------------------------------------------------------------------
# Google Places API (official) — opt-in only, quota-capped.
# ---------------------------------------------------------------------------

@register_connector("places")
class PlacesConnector:
    """Official Google Places API (New) Text Search.

    Disabled unless ``UGA_PLACES_API_KEY`` is set AND ``places`` appears in
    ``UGA_PROSPECTING_SEARCH_PROVIDERS``. Results are capped by
    ``UGA_PLACES_MAX_RESULTS`` (default 20/run) to respect quota. Stores
    only organisation-level fields: name, website, formatted address,
    business status — never reviews or personal data.
    """

    name = "places"
    simulated = False
    _ENDPOINT = "https://places.googleapis.com/v1/places:searchText"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._quota_used = 0

    def _api_key(self) -> str | None:
        return getattr(self._settings, "places_api_key", None) or None

    async def search(self, query: str, *,
                     max_results: int = 10,
                     timeout: float | None = None) -> list[SourceResult]:
        import httpx

        key = self._api_key()
        if not key:
            return []
        cap = int(getattr(self._settings, "places_max_results", 20) or 20)
        remaining = max(0, cap - self._quota_used)
        if remaining <= 0:
            logger.info("places quota exhausted for this run")
            return []
        q = (query or "").strip()
        if not q:
            return []
        eff_timeout = min(float(timeout or CONNECTOR_TIMEOUT), 20.0)
        body = {
            "textQuery": q[:400],
            "pageSize": min(max_results, remaining, 20),
            "languageCode": "en",
        }
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": key,
            "X-Goog-FieldMask": (
                "places.id,places.displayName,places.websiteUri,"
                "places.formattedAddress,places.businessStatus,"
                "places.types"),
        }
        try:
            async with httpx.AsyncClient(timeout=eff_timeout,
                                         trust_env=False) as client:
                resp = await client.post(self._ENDPOINT, json=body,
                                         headers=headers)
                if resp.status_code != 200:
                    logger.warning("places HTTP %s", resp.status_code)
                    return []
                data = resp.json()
        except Exception as exc:
            logger.warning("places failed: %s", type(exc).__name__)
            return []
        self._quota_used += len(data.get("places") or [])
        out: list[SourceResult] = []
        for p in (data.get("places") or [])[:max_results]:
            if not isinstance(p, dict):
                continue
            name = ((p.get("displayName") or {}).get("text") or "").strip()
            website = (p.get("websiteUri") or "").strip()
            if not name or not website:
                continue
            out.append(SourceResult(
                type="search_result",
                ref=website,
                title=name[:200],
                url=website,
                content=(p.get("formattedAddress") or "")[:400],
                connector=self.name,
                simulated=False,
                metadata={
                    "places_id": p.get("id"),
                    "business_status": p.get("businessStatus"),
                    "types": p.get("types") or [],
                    "has_website": True,
                },
            ))
        return out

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

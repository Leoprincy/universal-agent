"""Stage 8: target-profile-driven search query generation."""

from __future__ import annotations

import re
from typing import Any, Optional

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "in", "into", "is", "it", "of", "on", "or", "that", "the", "to",
    "with", "via", "using", "who", "whom", "their", "they",
}


def _clean(value: Optional[str], limit: int = 160) -> str:
    return " ".join((value or "").split())[:limit]


def _items(value: Any) -> list[str]:
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()][:10]
    if isinstance(value, str) and value.strip():
        return [value.strip()[:120]]
    return []


def build_prospect_queries(
    profile: dict[str, Any],
    project: dict[str, Any],
    *,
    cap: int = 4,
) -> list[str]:
    """Generate focused search queries from a target profile.

    ``profile``/``project`` are plain dicts so this stays pure and testable.
    Queries prefer short keyword phrases — long sentences AND poorly on
    keyword search backends.
    """
    industries = _items(profile.get("industries"))
    keywords = _items(profile.get("keywords"))
    geo = _clean(profile.get("geography"), 80)
    audience = _clean(profile.get("target_audience"), 80)
    needs = _clean(profile.get("business_needs"), 80)
    constraints = _clean(profile.get("search_constraints"), 80)
    pname = _clean(project.get("name"), 80)

    queries: list[str] = []
    seen: set[str] = set()

    def add(q: str) -> None:
        q = _clean(q, 200)
        key = q.lower()
        if q and key not in seen:
            seen.add(key)
            queries.append(q)

    # Industry + geography combos — the highest-signal queries.
    for ind in industries[:3]:
        base = ind
        if geo:
            add(f"{base} {geo}")
        add(base)
    # Keyword + need combos.
    for kw in keywords[:3]:
        add(f"{kw} {geo}".strip() if geo else kw)
    if needs:
        add(f"{needs} {geo}".strip() if geo else needs)
    if audience:
        add(f"{audience} {geo}".strip() if geo else audience)
    if constraints:
        add(constraints)
    # Fallback: project context so a sparse profile still searches.
    if pname and len(queries) < cap:
        add(f"{pname} {geo}".strip() if geo else pname)
    # ICP-driven directory/association/list queries — these surface pages
    # that enumerate organisations (member lists, city guides) rather than
    # articles about the market.
    if geo:
        for ind in industries[:2]:
            if len(queries) >= cap:
                break
            add(f"{ind} {geo} official website")
            add(f"{ind} {geo} association members")
            add(f"list of {ind} businesses {geo}")
    return queries[: max(1, cap)]

"""Research-mission helpers: query planning, dedup, opportunity scoring.

Pure functions — no I/O, no model calls. The orchestrator composes these
around the connector/fetcher/provider layers.

Scoring is deterministic and explainable: every opportunity gets a 0-100
score computed from six weighted factors, with a per-factor breakdown
stored alongside the opportunity so a human can audit exactly why it was
ranked where it was. Model-supplied fields are treated as hypotheses;
the score never invents market data.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Optional

# ── search-query planning ────────────────────────────────────────────────

_QUERY_TEMPLATES = (
    "{objective}",
    "{objective} {audience}",
    "{objective} {geography}",
    "{objective} {category}",
)

# Always-on generic expansions, appended after context-specific queries so
# they only appear when the query budget allows.
_GENERIC_TEMPLATES = (
    "{objective} competitors alternatives",
    "{objective} problems challenges",
)


def _clean(value: Optional[str], limit: int = 200) -> str:
    return " ".join((value or "").split())[:limit]


def build_search_queries(
    objective: str,
    *,
    project_name: str = "",
    category: str = "",
    target_audience: str = "",
    description: str = "",
    parameters: Optional[dict[str, Any]] = None,
    cap: int = 4,
) -> list[str]:
    """Expand an objective into a small set of distinct search queries.

    Queries are assembled from the objective plus whatever context is
    actually available (project fields and optional run parameters). No
    product-specific assumptions are baked in — empty dimensions simply
    produce fewer, still-valid queries.
    """
    params = parameters or {}
    audience = _clean(
        params.get("target_audience") or target_audience, 120)
    geography = _clean(params.get("geography"), 120)
    market = _clean(
        params.get("market_category") or category or project_name, 120)
    competitors = params.get("competitors") or []
    competitor_hint = ""
    if isinstance(competitors, (list, tuple)) and competitors:
        competitor_hint = " vs " + ", ".join(
            _clean(str(c), 60) for c in competitors[:3] if str(c).strip())
    elif isinstance(competitors, str) and competitors.strip():
        competitor_hint = " vs " + competitors.strip()[:120]

    base = _clean(objective, 300)
    if not base:
        return []
    ctx = {
        "objective": base,
        "audience": audience,
        "geography": geography,
        "category": market,
    }
    queries: list[str] = []
    seen: set[str] = set()

    def add(q: str) -> None:
        q = _clean(q, 400)
        key = q.lower()
        if q and key not in seen:
            seen.add(key)
            queries.append(q)

    add(base)
    # Compact keyword queries first: long natural-language objectives AND
    # poorly on keyword search backends, so short market-focused queries
    # must appear before the budget is consumed by expansions. Keyword
    # windows of significant tokens ("part-time staffing hiring") match
    # far better than full phrases on engines like HN Algolia.
    junk_categories = {"", "other", "general", "uncategorized", "misc"}
    useful_category = (
        category if category.lower() not in junk_categories else "")

    def _key_tokens(text: str) -> list[str]:
        return [t for t in _TOKEN_RE.findall((text or "").lower())
                if t not in _STOPWORDS]

    mkt_tok = _key_tokens(market)
    aud_tok = _key_tokens(audience)
    geo_tok = _key_tokens(geography)
    compact_candidates: list[str] = []
    if len(mkt_tok) >= 2:
        compact_candidates.append(" ".join(mkt_tok[:3]))
        if len(mkt_tok) >= 5:
            # A later window keeps the head term but adds tail context —
            # e.g. "staffing hourly hiring" beats "time staffing hourly".
            compact_candidates.append(" ".join(mkt_tok[2:5]))
        elif len(mkt_tok) >= 4:
            compact_candidates.append(" ".join(mkt_tok[1:4]))
        if geo_tok:
            compact_candidates.append(
                " ".join(mkt_tok[:2] + geo_tok[:2]))
    if len(aud_tok) >= 3:
        compact_candidates.append(" ".join(aud_tok[:3]))
    if useful_category:
        compact_candidates.append(f"{useful_category} market trends")
    for compact in compact_candidates:
        compact = compact.strip()[:200]
        if compact.lower() != base.lower():
            add(compact)
    # High-signal context expansions outrank generic templates.
    if competitor_hint:
        add(f"{base}{competitor_hint}")
    if params.get("constraints"):
        constraint = _clean(str(params["constraints"]), 160)
        add(f"{base} {constraint}")
    for tmpl in _QUERY_TEMPLATES[1:]:
        filled = tmpl.format(**ctx).strip()
        # Skip templates that collapse to just the objective.
        if filled != base:
            add(filled)
    for tmpl in _GENERIC_TEMPLATES:
        add(tmpl.format(**ctx).strip())
    # Description-derived keyword query when nothing else differentiated.
    if description and len(queries) < cap:
        add(f"{market or project_name} {description[:120]}")
    return queries[: max(1, cap)]


# ── opportunity deduplication ────────────────────────────────────────────

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "in", "into", "is", "it", "of", "on", "or", "that", "the", "to",
    "with", "via", "using",
}


def normalize_title(title: str) -> str:
    return " ".join(_TOKEN_RE.findall((title or "").lower()))


def _tokens(title: str) -> set[str]:
    return {t for t in _TOKEN_RE.findall((title or "").lower())
            if t not in _STOPWORDS}


def title_similarity(a: str, b: str) -> float:
    """Jaccard similarity over content tokens (0.0-1.0)."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def is_duplicate_title(candidate: str, existing_titles: Iterable[str],
                       threshold: float = 0.8) -> bool:
    """True when `candidate` duplicates any existing title.

    Exact normalized match always duplicates; otherwise token Jaccard
    similarity at/above `threshold` is treated as the same opportunity —
    this is what stops repeated research runs from re-creating the same
    recommendation under slightly different wording.
    """
    norm = normalize_title(candidate)
    for existing in existing_titles:
        if normalize_title(existing) == norm:
            return True
        if title_similarity(candidate, existing) >= threshold:
            return True
    return False


# ── deterministic opportunity scoring ────────────────────────────────────

_IMPACT_SCORE = {"low": 0.30, "medium": 0.60, "high": 0.85, "critical": 1.00}
_EFFORT_SCORE = {"low": 1.00, "medium": 0.60, "high": 0.30}
_COST_SCORE = {"low": 0.90, "medium": 0.55, "high": 0.25}
_VALIDATE_SCORE = {"days": 0.90, "weeks": 0.60, "months": 0.30}

# factor -> (weight, how the sub-score is derived)
_SCORE_WEIGHTS = {
    "potential_impact": 0.25,
    "evidence_strength": 0.25,
    "feasibility": 0.15,
    "cost_effort": 0.15,
    "time_to_validate": 0.10,
    "risk": 0.10,
}


def _risk_subscore(risks: list[str], assumptions: list[str]) -> float:
    n = len(risks) + len(assumptions)
    if n == 0:
        return 1.0
    if n == 1:
        return 0.70
    if n == 2:
        return 0.45
    return 0.20


def score_opportunity(
    *,
    estimated_impact: str,
    estimated_effort: str,
    estimated_cost: Optional[str] = None,
    time_to_validate: Optional[str] = None,
    risks: Optional[list[str]] = None,
    unsupported_assumptions: Optional[list[str]] = None,
    evidence_resolved: int = 0,
    evidence_refs_total: int = 0,
) -> dict[str, Any]:
    """Compute a transparent 0-100 opportunity score.

    Returns ``{"score": float, "breakdown": {...}, "formula": str}``.
    ``evidence_resolved`` counts evidence_refs that matched a real
    persisted source this run; unresolved refs score zero — the score can
    never be inflated by citations that do not exist.
    """
    risks = risks or []
    assumptions = unsupported_assumptions or []

    impact = _IMPACT_SCORE.get(estimated_impact, 0.60)
    # Evidence strength: up to 3 resolved sources → full marks.
    evidence = min(max(evidence_resolved, 0), 3) / 3.0
    feasibility = _EFFORT_SCORE.get(estimated_effort, 0.60)
    cost = _COST_SCORE.get(
        estimated_cost or "", _EFFORT_SCORE.get(estimated_effort, 0.60))
    validate = _VALIDATE_SCORE.get(time_to_validate or "", 0.50)
    risk = _risk_subscore(risks, assumptions)

    subscores = {
        "potential_impact": impact,
        "evidence_strength": evidence,
        "feasibility": feasibility,
        "cost_effort": cost,
        "time_to_validate": validate,
        "risk": risk,
    }
    score = round(
        100.0 * sum(_SCORE_WEIGHTS[k] * subscores[k] for k in _SCORE_WEIGHTS),
        1,
    )
    breakdown = {
        k: {
            "weight": _SCORE_WEIGHTS[k],
            "subscore": round(subscores[k], 3),
            "contribution": round(
                100.0 * _SCORE_WEIGHTS[k] * subscores[k], 1),
        }
        for k in _SCORE_WEIGHTS
    }
    breakdown["evidence_strength"]["resolved_refs"] = evidence_resolved
    breakdown["evidence_strength"]["declared_refs"] = evidence_refs_total
    breakdown["risk"]["risk_count"] = len(risks)
    breakdown["risk"]["assumption_count"] = len(assumptions)
    breakdown["cost_effort"]["estimated_cost"] = estimated_cost
    breakdown["cost_effort"]["note"] = (
        "derived from estimated_effort" if estimated_cost is None else "model estimate"
    )
    breakdown["time_to_validate"]["time_to_validate"] = time_to_validate
    return {
        "score": score,
        "score_version": "uga-score-v1",
        "computed_by": "deterministic",
        "formula": (
            "score = 100 * Σ weight_i * subscore_i over "
            "potential_impact(.25) evidence_strength(.25) feasibility(.15) "
            "cost_effort(.15) time_to_validate(.10) risk(.10)"
        ),
        "breakdown": breakdown,
    }

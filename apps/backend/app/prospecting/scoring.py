"""Stage 8: deterministic, explainable prospect qualification scoring."""

from __future__ import annotations

import re
from typing import Any, Optional

_SCORE_VERSION = "prospect-score-v2"

_WEIGHTS = {
    "industry_match": 0.20,
    "geography_match": 0.12,
    "type_match": 0.08,
    "relevance_match": 0.18,
    "evidence_strength": 0.20,
    "entity_confidence": 0.12,
    "exclusion_penalty": 0.10,
}

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(text: Optional[str]) -> set[str]:
    return set(_TOKEN_RE.findall((text or "").lower()))


def _contains_any(haystack: str, needles: list[str]) -> bool:
    h = (haystack or "").lower()
    return any(n.strip() and n.strip().lower() in h for n in needles)


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def score_prospect(
    profile: dict[str, Any],
    prospect: dict[str, Any],
    *,
    evidence_count: int = 0,
    fetched_count: int = 0,
    entity_confidence: float = 0.2,
) -> dict[str, Any]:
    """Compute a transparent 0-100 qualification score.

    ``profile`` and ``prospect`` are plain dicts. All factors are
    deterministic; missing evidence lowers the score, never raises it.
    Returns ``{"score", "breakdown", "formula", "score_version"}``.
    """
    industries = [str(i) for i in (profile.get("industries") or [])]
    excluded_ind = [str(i) for i in (profile.get("excluded_industries") or [])]
    excluded_types = [str(t) for t in (profile.get("excluded_types") or [])]
    geo = str(profile.get("geography") or "")
    target_type = str(profile.get("target_type") or "organization")
    keywords = [str(k) for k in (profile.get("keywords") or [])]
    needs = str(profile.get("business_needs") or "")
    characteristics = [
        str(c) for c in (profile.get("desired_characteristics") or [])]

    p_industry = str(prospect.get("industry") or "")
    p_type = str(prospect.get("prospect_type") or "organization")
    p_geo = str(prospect.get("geography") or "")
    p_name = str(prospect.get("name") or "")
    p_desc = str(prospect.get("description") or "")
    p_domain = str(prospect.get("normalized_domain") or "")

    # ── industry match ──
    ind_text = " ".join(x for x in (p_industry, p_desc, p_name) if x)
    if not industries:
        ind_score = 0.5  # no constraint declared — neutral
    elif _contains_any(ind_text, industries):
        ind_score = 1.0
    else:
        ind_score = _jaccard(_tokens(ind_text), _tokens(" ".join(industries)))
        ind_score = min(1.0, ind_score * 2.0)  # soften partial overlap

    # ── geography match ──
    if not geo:
        geo_score = 0.5
    elif not p_geo:
        geo_score = 0.3  # unknown geography — weak
    else:
        geo_score = 1.0 if geo.lower() in p_geo.lower() or \
            p_geo.lower() in geo.lower() else \
            _jaccard(_tokens(p_geo), _tokens(geo))

    # ── type match ──
    if not target_type or target_type == "organization":
        type_score = 0.8 if p_type in ("organization", "business",
                                       "employer") else 0.4
    elif target_type == p_type:
        type_score = 1.0
    elif target_type == "employer" and p_type in ("business", "organization"):
        type_score = 0.7
    else:
        type_score = 0.3

    # ── relevance: keywords, needs, characteristics vs prospect text ──
    rel_text = " ".join(x for x in (p_name, p_desc, p_domain) if x)
    rel_terms = keywords + characteristics
    if needs:
        rel_terms = rel_terms + [w for w in _tokens(needs) if len(w) > 3][:8]
    if not rel_terms:
        rel_score = 0.4
    else:
        hits = sum(
            1 for t in rel_terms
            if t.strip() and t.strip().lower() in rel_text.lower())
        rel_score = min(1.0, hits / max(2.0, len(rel_terms) * 0.5))

    # ── evidence strength ──
    if evidence_count <= 0:
        ev_score = 0.0
    elif fetched_count > 0 and fetched_count >= evidence_count:
        ev_score = min(1.0, 0.5 + 0.5 * min(evidence_count, 3) / 3.0)
    else:
        ev_score = min(0.7, 0.3 + 0.4 * min(evidence_count, 3) / 3.0)

    # ── exclusion penalty ──
    penalty = 0.0
    reasons: list[str] = []
    if excluded_ind and _contains_any(ind_text, excluded_ind):
        penalty = 1.0
        reasons.append("matches excluded industry")
    if excluded_types and p_type.lower() in [
            t.lower() for t in excluded_types]:
        penalty = max(penalty, 0.8)
        reasons.append("matches excluded prospect type")
    exclusion_score = 1.0 - penalty

    # ── entity confidence (identity certainty ≠ commercial potential) ──
    conf = max(0.0, min(1.0, float(entity_confidence or 0.0)))

    subscores = {
        "industry_match": round(ind_score, 3),
        "geography_match": round(geo_score, 3),
        "type_match": round(type_score, 3),
        "relevance_match": round(rel_score, 3),
        "evidence_strength": round(ev_score, 3),
        "entity_confidence": round(conf, 3),
        "exclusion_penalty": round(exclusion_score, 3),
    }
    raw = sum(_WEIGHTS[k] * subscores[k] for k in _WEIGHTS)
    score = round(100.0 * raw, 1)
    breakdown = {
        k: {
            "weight": _WEIGHTS[k],
            "subscore": subscores[k],
            "contribution": round(100.0 * _WEIGHTS[k] * subscores[k], 1),
        }
        for k in _WEIGHTS
    }
    breakdown["evidence_strength"]["evidence_count"] = evidence_count
    breakdown["evidence_strength"]["fetched_count"] = fetched_count
    if reasons:
        breakdown["exclusion_penalty"]["reasons"] = reasons
    return {
        "score": score,
        "score_version": _SCORE_VERSION,
        "computed_by": "deterministic",
        "formula": (
            "score = 100 * Σ weight_i * subscore_i over "
            "industry_match(.20) geography_match(.12) type_match(.08) "
            "relevance_match(.18) evidence_strength(.20) "
            "entity_confidence(.12) exclusion_penalty(.10)"),
        "breakdown": breakdown,
        "exclusion_reasons": reasons,
    }

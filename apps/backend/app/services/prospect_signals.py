"""Prospect signal observations — structured facts collected about a
prospect, stored on ``prospect.metadata_json["signals"]``.

Design (independent reimplementation): every signal is recorded as an
OBSERVATION — ``{value, source, confidence, collected_at}`` — never a
schema column, so new collectors need no migration and provenance
travels with the fact. Signals feed qualification review, personalization
copy, and send-window timezone hints; they never auto-qualify a prospect.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.database.models import Prospect, ProspectEvidence

# category: maps | profile | contact
# value_type: num | text | bool
SIGNAL_CATALOG: list[dict[str, Any]] = [
    # ── Google Maps listing facts ──
    {
        "code": "MAPS_POSITION",
        "label": "Position in Maps results",
        "description": (
            "Rank of the business in the scrape result order for the "
            "query (1 = first listing). Lower positions are usually "
            "less visible locally — often better outreach targets."),
        "category": "maps",
        "value_type": "num",
        "confidence_floor": 0.0,
    },
    {
        "code": "REVIEW_RATING",
        "label": "Review rating",
        "description": (
            "Average star rating on Google Maps. A low rating is a "
            "reputation problem to solve; a high rating with few "
            "reviews means good but invisible."),
        "category": "maps",
        "value_type": "num",
        "confidence_floor": 0.0,
    },
    {
        "code": "REVIEW_COUNT",
        "label": "Number of reviews",
        "description": (
            "Review volume on Maps — a rough proxy for size and for how "
            "much attention the business pays to its online presence."),
        "category": "maps",
        "value_type": "num",
        "confidence_floor": 0.0,
    },
    {
        "code": "NO_WEBSITE",
        "label": "No website",
        "description": (
            "The listing has no website — only a phone number. Highest-"
            "intent signal for anyone selling web presence."),
        "category": "maps",
        "value_type": "bool",
        "confidence_floor": 0.0,
    },
    {
        "code": "PHONE_ONLY",
        "label": "Phone but nothing else",
        "description": (
            "Has a phone number but no website and no email found. "
            "Reachable only by phone — exclude from email campaigns."),
        "category": "maps",
        "value_type": "bool",
        "confidence_floor": 0.0,
    },
    {
        "code": "EMAIL_FOUND",
        "label": "Public email found",
        "description": (
            "A public email address was extracted from the business "
            "website during scraping."),
        "category": "contact",
        "value_type": "bool",
        "confidence_floor": 0.0,
    },
    {
        "code": "HAS_ONLINE_ORDERING",
        "label": "Online ordering/reservations",
        "description": (
            "The listing exposes order-online or reservation links — "
            "they already take transactions digitally."),
        "category": "maps",
        "value_type": "bool",
        "confidence_floor": 0.0,
    },
    {
        "code": "HAS_OWNER_INFO",
        "label": "Owner details listed",
        "description": (
            "Google lists owner/manager details for the business — a "
            "possible direct decision-maker contact."),
        "category": "maps",
        "value_type": "bool",
        "confidence_floor": 0.0,
    },
    {
        "code": "PRICE_RANGE",
        "label": "Price range",
        "description": "The price tier Google shows for the business.",
        "category": "maps",
        "value_type": "text",
        "confidence_floor": 0.0,
    },
    {
        "code": "MAPS_TIMEZONE",
        "label": "Listing timezone",
        "description": (
            "IANA timezone of the listing — usable as the send-window "
            "timezone for this prospect's region."),
        "category": "maps",
        "value_type": "text",
        "confidence_floor": 0.0,
    },
    {
        "code": "CATEGORY",
        "label": "Primary category",
        "description": "The business's main Google Maps category.",
        "category": "maps",
        "value_type": "text",
        "confidence_floor": 0.0,
    },
]

_CATALOG_BY_CODE = {s["code"]: s for s in SIGNAL_CATALOG}


@dataclass
class SignalObservation:
    """One collected signal fact about a prospect."""
    code: str
    value: Any
    source: str = "unknown"
    confidence: float = 1.0
    collected_at: Optional[datetime] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "source": self.source,
            "confidence": self.confidence,
            "collected_at": (self.collected_at or datetime.now(
                timezone.utc)).isoformat(),
            "metadata": self.metadata or {},
        }


def catalog() -> list[dict[str, Any]]:
    return [dict(s) for s in SIGNAL_CATALOG]


def get_signals(prospect: Prospect) -> dict[str, dict[str, Any]]:
    meta = prospect.metadata_json or {}
    return dict(meta.get("signals") or {})


def record_signals(session: Session, prospect: Prospect,
                   observations: list[SignalObservation],
                   *, evidence: bool = True) -> int:
    """Merge observations into prospect metadata. Returns count written.

    Only catalog codes are accepted; unknown codes are skipped. Each
    write also stores a compact ProspectEvidence row so the observation
    is auditable and feeds evidence-quality scoring.
    """
    if not observations:
        return 0
    meta = dict(prospect.metadata_json or {})
    signals = dict(meta.get("signals") or {})
    now = datetime.now(timezone.utc)
    written = 0
    for obs in observations:
        spec = _CATALOG_BY_CODE.get(obs.code)
        if spec is None:
            continue
        floor = float(spec.get("confidence_floor") or 0.0)
        if obs.confidence < floor:
            continue
        signals[obs.code] = obs.to_dict()
        written += 1
        if evidence:
            session.add(ProspectEvidence(
                id=str(uuid.uuid4()),
                prospect_id=prospect.id, project_id=prospect.project_id,
                source_title=f"signal:{obs.code}",
                source_provider=obs.source,
                evidence_type="signal",
                evidence_text=(
                    f"{spec['label']}: {obs.value!r} "
                    f"(confidence {obs.confidence:.2f})"),
                fetched_at=now,
                verification_status="unverified",
                metadata_json={"signal": obs.code,
                               "value": obs.value,
                               "source": obs.source},
            ))
    if written:
        meta["signals"] = signals
        prospect.metadata_json = meta
    return written


def signal_value(prospect: Prospect, code: str) -> Any:
    obs = get_signals(prospect).get(code)
    return obs.get("value") if obs else None


def truthy(prospect: Prospect, code: str) -> bool:
    v = signal_value(prospect, code)
    return bool(v) if not isinstance(v, str) else v.lower() in (
        "true", "yes", "1")


def maps_entry_observations(entry: dict[str, Any], *,
                            rank: int,
                            source: str = "google_maps") -> list[SignalObservation]:
    """Map one scraper result record to catalog observations."""
    obs: list[SignalObservation] = [
        SignalObservation("MAPS_POSITION", rank, source=source),
    ]
    if entry.get("review_rating") is not None:
        obs.append(SignalObservation(
            "REVIEW_RATING", float(entry["review_rating"]),
            source=source))
    if entry.get("review_count") is not None:
        obs.append(SignalObservation(
            "REVIEW_COUNT", int(entry["review_count"]), source=source))
    website = (entry.get("web_site") or "").strip()
    obs.append(SignalObservation("NO_WEBSITE", not bool(website),
                                 source=source))
    emails = entry.get("emails") or []
    obs.append(SignalObservation("EMAIL_FOUND", bool(emails),
                                 source=source))
    obs.append(SignalObservation(
        "PHONE_ONLY",
        bool((entry.get("phone") or "").strip())
        and not website and not emails,
        source=source))
    obs.append(SignalObservation(
        "HAS_ONLINE_ORDERING",
        bool(entry.get("order_online") or entry.get("reservations")),
        source=source))
    owner = entry.get("owner") or {}
    obs.append(SignalObservation(
        "HAS_OWNER_INFO",
        bool(owner.get("name") or owner.get("links")),
        source=source))
    if entry.get("price_range"):
        obs.append(SignalObservation(
            "PRICE_RANGE", str(entry["price_range"]), source=source))
    if entry.get("timezone"):
        obs.append(SignalObservation(
            "MAPS_TIMEZONE", str(entry["timezone"]), source=source))
    category = entry.get("category") or (
        (entry.get("categories") or [None])[0])
    if category:
        obs.append(SignalObservation(
            "CATEGORY", str(category), source=source))
    return obs

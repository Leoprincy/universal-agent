"""Send-window gating — business-hours delivery for campaigns.

Sellbird-style behaviour: cold outreach goes out only inside a
configured window so messages land while the recipient is plausibly
at their desk, instead of 3am batch sends. Replies are NOT gated —
a person who replied expects a timely answer.

Configuration lives in project metadata (no schema change)::

    metadata.outreach.send_window = {
        "enabled": true,
        "timezone": "Asia/Kolkata",   # IANA name; default "UTC"
        "start_hour": 9,              # local hour, inclusive
        "end_hour": 17,               # local hour, exclusive
        "weekdays_only": true,        # Mon-Fri in the window's zone
    }

Absent or ``enabled: false`` → no gating (default). Evaluation uses
``datetime.now`` in the configured zone via stdlib ``zoneinfo``; an
unknown timezone falls back to UTC rather than failing sends.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULTS = {
    "enabled": False,
    "timezone": "UTC",
    "start_hour": 9,
    "end_hour": 17,
    "weekdays_only": True,
}


def window_config(metadata: dict[str, Any]) -> dict[str, Any]:
    """Effective send-window config from project metadata."""
    raw = ((metadata or {}).get("outreach") or {}).get("send_window") or {}
    cfg = dict(DEFAULTS)
    if isinstance(raw, dict):
        cfg.update({k: raw[k] for k in DEFAULTS if k in raw})
    cfg["enabled"] = bool(cfg["enabled"])
    try:
        cfg["start_hour"] = int(cfg["start_hour"])
        cfg["end_hour"] = int(cfg["end_hour"])
    except (TypeError, ValueError):
        cfg["start_hour"], cfg["end_hour"] = 9, 17
    cfg["weekdays_only"] = bool(cfg["weekdays_only"])
    return cfg


def _zone(name: Any) -> ZoneInfo:
    try:
        return ZoneInfo(str(name or "UTC"))
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def in_window(cfg: dict[str, Any],
              now: Optional[datetime] = None) -> bool:
    """True when ``now`` (UTC-aware or naive=UTC) is inside the window."""
    if not cfg.get("enabled"):
        return True
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    local = now.astimezone(_zone(cfg.get("timezone")))
    if cfg.get("weekdays_only") and local.weekday() >= 5:
        return False
    return cfg["start_hour"] <= local.hour < cfg["end_hour"]


def outside_window(metadata: dict[str, Any],
                   now: Optional[datetime] = None) -> bool:
    """Convenience for the campaign executor: True = defer this send."""
    return not in_window(window_config(metadata), now)

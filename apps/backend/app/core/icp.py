"""Project-level ICP / region / approved-facts settings.

Stored in ``project.metadata_json["icp"]`` — no schema migration:

    {
      "region": "Hyderabad, India",
      "language": "en",
      "icp": "Independent food businesses ...",
      "approved_facts": ["...", "..."],
      "do_not_state": ["commission/markup is unverified", ...]
    }

Research and prospecting read these as DEFAULTS; explicit run parameters
always win. This stops runs from silently assuming a different market.
"""
from __future__ import annotations

from typing import Any, Optional

ICP_KEYS = ("region", "language", "icp", "approved_facts", "do_not_state")


def project_icp(metadata: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Return the normalized ICP block from project metadata."""
    raw = ((metadata or {}).get("icp") or {})
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for k in ("region", "language", "icp"):
        v = raw.get(k)
        if isinstance(v, str) and v.strip():
            out[k] = " ".join(v.split())[:300]
    for k in ("approved_facts", "do_not_state"):
        v = raw.get(k)
        if isinstance(v, list):
            out[k] = [str(x).strip()[:500] for x in v if str(x).strip()][:20]
        elif isinstance(v, str) and v.strip():
            out[k] = [v.strip()[:500]]
    return out


def research_param_defaults(project_metadata: Optional[dict[str, Any]],
                            target_audience: Optional[str] = None
                            ) -> dict[str, Any]:
    """Defaults merged UNDER explicit run parameters.

    geography falls back to icp.region; target_audience to the project
    field; approved facts are carried separately (not a search param).
    """
    icp = project_icp(project_metadata)
    out: dict[str, Any] = {}
    if icp.get("region"):
        out["geography"] = icp["region"]
    if target_audience:
        out["target_audience"] = target_audience
    return out


def icp_query_hints(icp: dict[str, Any]) -> list[str]:
    """ICP-driven query fragments for discovery (directories, lists,
    associations) — used only when the profile doesn't override."""
    hints: list[str] = []
    region = icp.get("region") or ""
    if region:
        hints.append(region)
    return hints

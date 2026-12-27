"""Prospect admission gate — an item becomes a prospect ONLY if it is an
organisation of the target type with its own website/domain.

Hard-rejects publishers, social/forum sites, directories used as sources,
map objects without names, legislation, job boards and file dumps. Every
verdict is stored (prospect.metadata_json["gate"] / run stats) so rejects
are auditable, never silent.
"""
from __future__ import annotations

import re
import socket
from typing import Any, Optional
from urllib.parse import urlparse

# Domains that can NEVER be a prospect's own site. Matched as suffix on
# the registrable host (handles subdomains like m.facebook.com).
HARD_REJECT_DOMAINS = {
    # news / articles / blogs / forums / social
    "news.ycombinator.com", "ycombinator.com", "reddit.com", "quora.com",
    "stackoverflow.com", "medium.com", "substack.com", "blogspot.com",
    "wordpress.com", "tumblr.com", "wikipedia.org", "wikimedia.org",
    "facebook.com", "instagram.com", "x.com", "twitter.com", "youtube.com",
    "tiktok.com", "threads.net", "pinterest.com", "linkedin.com",
    "snapchat.com", "telegram.org", "discord.com", "discord.gg",
    # directories / aggregators / maps used as sources
    "google.com", "bing.com", "yahoo.com", "duckduckgo.com", "yelp.com",
    "justdial.com", "indiamart.com", "sulekha.com", "indiaMART.com".lower(),
    "urbancompany.com", " zomato.com".strip(), "swiggy.com",
    "tripadvisor.com", "tripadvisor.in", "mouthshut.com", "justdial.co.in",
    "sulekha.co.in", "yellowpages.com", "manta.com", "dnb.com",
    "crunchbase.com", "opencorporates.com", "mapquest.com",
    "openstreetmap.org", "mapcarta.com", "foursquare.com",
    "chamberofcommerce.com",
    # OTAs / hotel & travel booking (a listing page is not the business)
    "makemytrip.com", "goibibo.com", "yatra.com", "cleartrip.com",
    "easemytrip.com", "ixigo.com", "agoda.com", "booking.com",
    "expedia.com", "hotels.com", "trip.com", "airbnb.com", "oyo.com",
    "oyo.rooms", "treebo.com", "stayzilla.com", "homestays.com",
    # food & local directories / review platforms
    "homefoodi.com", "eazydiner.com", "dineout.co.in", "dineout.com",
    "restaurantguru.com", "restaurantni.com", "magicpin.com",
    "burrp.com", "reload.in", "hoichoi.com", "wheree.com",
    "mappls.com", "mapmyindia.com", "mappls.com",
    # blogs / award / creative directories
    "blogger.com", "litawards.com", "thehindu.com", "hindustantimes.com",
    "deccanchronicle.com", "timesofindia.indiatimes.com",
    "indiatimes.com", "ndtv.com", "thebetterindia.com",
    "enidhi.net", "foodaholix.com", "foodaholix.in", "plantspack.com",
    # hotel-booking doorway domains (e.g. *.hyderabad-hotel.com)
    "hyderabad-hotel.com",
    # job boards
    "naukri.com", "foundit.com", "monster.com", "shine.com",
    "glassdoor.com", "indeed.com", "naukri.in", "monsterindia.com",
    "cutshort.io", "instahyre.com", "linkedin.com/jobs",
    # government / legislation / reference
    "gov.in", "nic.in", "gov", "wikipedia.org", "legislature",
    "indiacode.nic.in", "prsindia.org", "PRS India".lower(),
    # file/asset hosts
    "drive.google.com", "docs.google.com", "dropbox.com",
    "wetransfer.com", "mega.nz", "mediafire.com",
    "goo.gl", "maps.app.goo.gl", "maps.google.com", "share.google",
}

# TLD-ish or host patterns that indicate non-ownable platforms.
HARD_REJECT_HOST_RE = re.compile(
    r"(^|\.)(blogspot|wordpress|wixsite|weebly|sites\.google|"
    r"github\.io|gitlab\.io|netlify\.app|vercel\.app|herokuapp\.com|"
    r"amazonaws\.com|cloudfront\.net)(\.|$)", re.I)

_ARTICLE_TITLE_RE = re.compile(
    r"(?i)\b(why|how|what|when|where|who|which|is|are|was|were|does|"
    r"do|did|can|could|should|the|a|an|top \d+|best \d+|guide to|"
    r"everything you need|step[- ]by[- ]step|vs\.?|versus|"
    r"explained|review|analysis|opinion|news|update|announcement|"
    r"report|study|survey|trend|forecast|list of|meet the|"
    r"inside|behind|secret|hack|tips?|ideas?)\b")

_BAD_ORG_NAMES = {
    "home", "welcome", "official site", "website", "online",
    "login", "search", "menu", "about us", "contact", "news", "blog",
    "careers", "jobs", "hiring", "apply", "restaurants", "restaurant",
    "cafe", "cafes", "food", "services", "solutions", "business",
    "businesses", "company", "companies", "shop", "store", "stores",
    "place", "local business", "listing", "directory", "results",
    "manage booking", "manage bookings", "open app", "list your restaurant",
    "investor relations", "newsletters", "newsletter", "blogs", "blog",
    "reserve", "booking", "book a table", "explore", "discover",
    "offers", "deals", "gallery", "videos", "press", "locations",
    "our story", "sustainability", "responsible dining",
}

_PDF_RE = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|csv)(\?|#|$)", re.I)
_DOMAIN_AS_NAME_RE = re.compile(
    r"(?i)\b[a-z0-9-]+\.(com|in|co|net|org|io)\b")


def _host_of(url: str) -> str:
    try:
        h = urlparse(url if "://" in url else f"https://{url}").netloc.lower()
        return h.split("@").pop().split(":")[0]
    except Exception:
        return ""


def _is_hard_reject_host(host: str) -> bool:
    h = host[4:] if host.startswith("www.") else host
    if not h:
        return True
    if h in HARD_REJECT_DOMAINS or any(
            h == d or h.endswith("." + d) for d in HARD_REJECT_DOMAINS):
        return True
    return bool(HARD_REJECT_HOST_RE.search(h))


def looks_like_article_title(title: str) -> bool:
    t = (title or "").strip()
    if not t or "?" in t:
        return True
    # Long titles with sentence structure are articles, not org names.
    if len(t) > 70:
        return True
    words = t.split()
    if len(words) >= 5 and _ARTICLE_TITLE_RE.search(t):
        return True
    return False


def _name_tokens(name: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (name or "").lower())
            if len(w) > 2}


def domain_resolves(host: str, timeout: float = 5.0) -> bool:
    try:
        socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
        return True
    except Exception:
        return False


def homepage_matches_name(page_title: str, page_text: str,
                          org_name: str) -> bool:
    """True when the fetched homepage plausibly belongs to org_name:
    at least one significant name token appears in the page title or
    early body text."""
    tokens = _name_tokens(org_name)
    if not tokens:
        return False
    hay = ((page_title or "") + " " + (page_text or "")[:3000]).lower()
    hits = sum(1 for t in tokens if t in hay)
    # Single-word names need the token; multi-word need half the tokens.
    need = 1 if len(tokens) == 1 else max(1, len(tokens) // 2)
    return hits >= need


def evaluate_candidate(*, url: str, title: str = "", snippet: str = "",
                       page_text: str = "", page_title: str = "",
                       source_type: str = "", org_name: Optional[str] = None,
                       verified_fetch: bool = False,
                       provider: str = "",
                       require_verified_fetch: bool = False
                       ) -> dict[str, Any]:
    """Decide whether a candidate may become a prospect.

    Returns {"verdict": "accept"|"reject", "reason": str,
             "checks": {...}} — every rejection carries a human reason.
    """
    checks: dict[str, Any] = {}
    host = _host_of(url)
    checks["host"] = host

    if not host:
        return {"verdict": "reject", "reason": "no_parseable_host",
                "checks": checks}
    if _PDF_RE.search(url):
        return {"verdict": "reject", "reason": "file_not_organisation",
                "checks": checks}
    if _is_hard_reject_host(host):
        return {"verdict": "reject",
                "reason": f"platform_or_publisher_host:{host}",
                "checks": checks}

    name = (org_name or "").strip()
    checks["org_name"] = name or None
    if not name:
        return {"verdict": "reject", "reason": "no_organisation_name",
                "checks": checks}
    if name.lower() in _BAD_ORG_NAMES:
        return {"verdict": "reject", "reason": "generic_category_name",
                "checks": checks}
    if _DOMAIN_AS_NAME_RE.search(name):
        return {"verdict": "reject", "reason": "domain_used_as_name",
                "checks": checks}
    if looks_like_article_title(name):
        return {"verdict": "reject", "reason": "article_title_as_name",
                "checks": checks}

    # The candidate URL must be the org's own site (or a POI record
    # carrying its own website). Directory/social URLs already rejected.
    if source_type in ("news_article", "community_discussion", "blog",
                       "directory_listing", "job_posting", "government"):
        return {"verdict": "reject",
                "reason": f"source_type_not_prospect:{source_type}",
                "checks": checks}

    # Directory anchor-text names and title-only enrichment matches are
    # the weakest signals — require the org's own page to have been
    # fetched and name-verified.
    if (provider == "directory_extract" or require_verified_fetch) \
            and not verified_fetch:
        return {"verdict": "reject",
                "reason": "weak_name_source_unverified_fetch",
                "checks": checks}

    # Domain must resolve and the fetched homepage should match the name.
    checks["domain_resolves"] = domain_resolves(host)
    if not checks["domain_resolves"]:
        return {"verdict": "reject", "reason": "domain_does_not_resolve",
                "checks": checks}
    if verified_fetch:
        checks["homepage_name_match"] = homepage_matches_name(
            page_title or title, page_text or snippet, name)
        if not checks["homepage_name_match"]:
            return {"verdict": "reject",
                    "reason": "homepage_does_not_match_name",
                    "checks": checks}
    else:
        checks["homepage_name_match"] = None  # not fetched — weaker

    checks["verified_fetch"] = verified_fetch
    return {"verdict": "accept",
            "reason": "own_domain_org_verified" if verified_fetch
                      else "own_domain_org_unverified_fetch",
            "checks": checks}

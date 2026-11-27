"""Stage 8.1: deterministic entity extraction and source classification.

A source document is not an entity. This module classifies what a page
IS (org site, directory, job ad, article, ...) and extracts candidate
organization identities with explicit confidence — never treating an
article headline as an organization name.
"""

from __future__ import annotations

import re
from typing import Any, Optional
from urllib.parse import urlparse

# ── source-type classification ────────────────────────────────────────────

_JOB_URL_PATTERNS = (
    "indeed.com", "linkedin.com/jobs", "/jobs/", "/careers",
    "greenhouse.io", "lever.co", "workable.com", "smartrecruiters.com",
    "jobvite", "ashbyhq", "applytojob", "bamboohr.com/careers",
    "/job/", "job-", "-jobs",
)
_DIRECTORY_PATTERNS = (
    "yelp.com", "yellowpages", "bbb.org", "mapquest", "chamberofcommerce",
    "manta.com", "buzzfile", "dnb.com", "crunchbase.com",
    "google.com/maps", "bing.com/maps", "/business/", "/directory/",
    "/listing/", "opencorporates", "buzzfile",
)
_NEWS_PATTERNS = (
    "news.ycombinator.com/item", "nytimes.com", "washingtonpost.com",
    "bbc.com/news", "reuters.com", "apnews.com", "cnn.com",
    "/news/", "/article/", "/202", "/20",
)
_DISCUSSION_PATTERNS = (
    "reddit.com", "news.ycombinator.com/item", "quora.com",
    "stackoverflow", "discord", "forums", "/comments/",
)
_GOV_PATTERNS = (".gov", "usa.gov", "sec.gov", "ftc.gov", "dol.gov")
_BLOG_PATTERNS = ("medium.com", "substack.com", "blog", "wordpress",
                  "ghost.io", "tumblr")

_GENERIC_TITLE_RE = re.compile(
    r"(?i)\b(news|article|blog|post|story|update|breaking|latest|"
    r"analysis|opinion|review|guide|how to|why|what|when|where|"
    r"ask hn|show hn|launch hn|tell hn)\b")
_QUESTION_RE = re.compile(r"[?？]")

_HIRING_PATTERNS = [
    re.compile(r"(?i)\b([A-Z][A-Za-z0-9&' .-]{1,60}?)\s+(?:is\s+)?hiring\b"),
    re.compile(r"(?i)\bcareers?\s+(?:at|@|with)\s+([A-Z][A-Za-z0-9&' .-]{1,60})"),
    re.compile(r"(?i)\bjoin\s+(?:the\s+team\s+at\s+)?([A-Z][A-Za-z0-9&' .-]{1,60})"),
    re.compile(r"(?i)\b([A-Z][A-Za-z0-9&' .-]{1,60}?)\s+jobs?\b"),
]
_SUFFIX_RE = re.compile(
    r"(?i)\s*[|\-–—:]\s*[^|\-–—:]{1,60}$")
_BAD_NAME_WORDS = {
    "home", "welcome", "official", "site", "website", "online",
    "login", "sign in", "search", "menu", "about us", "contact",
    "news", "blog", "careers", "jobs", "hiring", "apply",
}

# Pure category labels are not organization names — a POI literally
# named "Restaurants" or "Cafe" is a map category, not a business.
_GENERIC_CATEGORY_NAMES = {
    "restaurant", "restaurants", "cafe", "cafes", "coffee shop",
    "coffee shops", "bar", "bars", "pub", "hotel", "hotels", "motel",
    "store", "stores", "shop", "shops", "business", "businesses",
    "company", "companies", "services", "solutions", "group",
    "retail", "restaurant supply", "food", "fast food", "diner",
    "diners", "bakery", "gym", "salon", "spa", "pharmacy", "market",
    "supermarket", "convenience store", "gas station", "parking",
    "place", "local business", "small business", "business listing",
    "listing", "directory", "search results", "results",
}


def _is_generic_category(name: str) -> bool:
    n = re.sub(r"\s+", " ", name.strip().lower())
    n = re.sub(r"^(the|a|an)\s+", "", n)
    return n in _GENERIC_CATEGORY_NAMES


def classify_source(url: str, text: str = "",
                    provider: str = "") -> str:
    """Classify a source document. Returns one of the source types."""
    u = (url or "").lower()
    t = (text or "").lower()
    if any(p in u for p in _GOV_PATTERNS):
        return "government"
    if any(p in u for p in _JOB_URL_PATTERNS) or \
            re.search(r"(?i)\b(apply now|job opening|we are hiring|"
                      r"now hiring|job description|salary range)\b", t):
        return "job_posting"
    if any(p in u for p in _DIRECTORY_PATTERNS) or \
            "/business/" in u:
        return "directory_listing"
    if provider == "hn_algolia" or any(p in u for p in _NEWS_PATTERNS):
        if "news.ycombinator.com" in u:
            return "community_discussion"
        return "news_article"
    if any(p in u for p in _DISCUSSION_PATTERNS):
        return "community_discussion"
    if any(p in u for p in _BLOG_PATTERNS):
        return "blog"
    if "/about" in u or "/company" in u or "/team" in u or \
            re.search(r"(?i)\b(our story|about us|who we are)\b", t):
        return "organization_website"
    return "unknown"


def clean_org_name(raw: str) -> Optional[str]:
    """Clean a candidate org name; reject generic/junk titles."""
    name = re.sub(r"\s+", " ", (raw or "").strip()).strip(" .,-:|")
    # Strip trailing site-name suffix: "Joe's Diner | Menu & Hours"
    name = _SUFFIX_RE.sub("", name).strip()
    name = re.sub(r"(?i)^(home|welcome to)\s+", "", name).strip()
    if len(name) < 3 or len(name) > 80:
        return None
    if _QUESTION_RE.search(name) or _GENERIC_TITLE_RE.search(name):
        return None
    if name.lower() in _BAD_NAME_WORDS:
        return None
    if _is_generic_category(name):
        return None
    if not re.search(r"[A-Za-z]", name):
        return None
    return name[:80]


def extract_org_from_title(title: str, url: str = "",
                           source_type: str = "") -> Optional[str]:
    """Deterministically extract an organization name from a title.

    Only returns a name when the title itself names an organization —
    never an article headline. Job/careers titles are parsed for the
    employer; directory titles for the listed business.
    """
    t = (title or "").strip()
    if not t:
        return None
    if source_type == "job_posting":
        for pat in _HIRING_PATTERNS:
            m = pat.search(t)
            if m:
                return clean_org_name(m.group(1))
        # "Company – Job Title" style
        m = re.match(r"^([A-Z][A-Za-z0-9&' .-]{1,50}?)\s*[-–—|]\s*"
                     r"(?!.*(?:hiring|jobs?|careers?))", t)
        if m:
            return clean_org_name(m.group(1))
        return None
    if source_type == "directory_listing":
        # "Business Name - City, ST" or "Business Name | Directory"
        m = re.match(r"^([^-|–—]{2,60}?)\s*[-–—|]\s*[^-–—|]{2,60}$", t)
        if m:
            return clean_org_name(m.group(1))
        m = re.match(r"^([A-Z][A-Za-z0-9&' .-]{1,50})\s+in\s+", t)
        if m:
            return clean_org_name(m.group(1))
        return clean_org_name(t)
    if source_type == "organization_website":
        return clean_org_name(t)
    if source_type == "map_poi":
        # POI titles ARE the place's own name — still subject to
        # generic-category rejection.
        return clean_org_name(t)
    # news/community/blog/unknown: titles are not org names
    return None


def domain_label(domain: str) -> str:
    """Human-ish label from a domain — low confidence, never 'verified'."""
    d = (domain or "").lower()
    for suf in (".com", ".org", ".net", ".io", ".co", ".us", ".biz"):
        if d.endswith(suf):
            d = d[: -len(suf)]
            break
    return d.replace("-", " ").replace("_", " ").strip()


def classify_candidate(source_type: str, has_name: bool,
                       verified_fetch: bool) -> str:
    """Map extraction outcome to a candidate classification."""
    if not has_name:
        return "article_only" if source_type in (
            "news_article", "community_discussion", "blog") else \
            "unidentified"
    if source_type == "directory_listing":
        return "directory_listing"
    if source_type == "job_posting":
        return "job_posting"
    if source_type in ("news_article", "community_discussion", "blog"):
        return "mentioned_organization"
    if source_type == "organization_website":
        return "identified_organization"
    if source_type == "map_poi":
        return "identified_organization"
    return "identified_organization" if verified_fetch else "unidentified"


# ── LLM enrichment contract (validated, bounded) ──────────────────────────

from pydantic import BaseModel, Field  # noqa: E402


class ExtractedOrg(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    role: str = Field(default="mentioned", max_length=20)
    industry: Optional[str] = Field(default=None, max_length=120)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class EnrichedSource(BaseModel):
    source_url: str = Field(max_length=2048)
    source_type: str = Field(default="unknown", max_length=40)
    organizations: list[ExtractedOrg] = Field(default_factory=list,
                                             max_length=5)
    notes: Optional[str] = Field(default=None, max_length=500)


VALID_SOURCE_TYPES = {
    "organization_website", "directory_listing", "job_posting",
    "news_article", "community_discussion", "blog", "government",
    "map_poi", "unknown",
}
VALID_ROLES = {"publisher", "mentioned", "subject"}


class EnrichmentBatch(BaseModel):
    sources: list[EnrichedSource] = Field(default_factory=list,
                                           max_length=12)
